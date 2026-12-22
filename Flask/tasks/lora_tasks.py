# Flask/tasks/lora_tasks.py
"""
P5 — Tâche Celery de calibration statistique Oracle (LoRA-inspired)
====================================================================
Entraîne automatiquement le modèle de correction de biais tous les 3 jours
(si ≥30 nouveaux forecast_outcome depuis le dernier entraînement).

Schedule : tous les 3 jours à 2h00 (queue llm — séquentiel avec Oracle pipeline)
"""

import logging

logger = logging.getLogger(__name__)

try:
    from Flask.celery_app import celery_app
except ImportError:
    from celery_app import celery_app


# ──────────────────────────────────────────────────────────────────────────────
# Tâche principale P5
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(name='tasks.oracle.lora_calibrate', bind=True, queue='llm', max_retries=0)
def lora_calibrate(self, force: bool = False):
    """
    P5 — Lance l'entraînement du modèle de calibration Oracle.

    1. Vérifie qu'il y a suffisamment de nouveaux outcomes (+10 minimum)
    2. Entraîne LogisticRegression (scénario) + LinearRegression (tension)
    3. Sauvegarde le pickle dans instance/oracle_calibration.pkl
    4. Exporte un dataset JSONL pour futur LoRA GPU
    5. Journalise dans instance/lora_history.db
    """
    logger.info("[LORA:TASK] Démarrage calibration P5 (force=%s)", force)

    try:
        from Flask.oracle.lora_trainer import train
        result = train(min_samples=30, force=force)
    except Exception as exc:
        logger.error("[LORA:TASK] Erreur : %s", exc, exc_info=True)
        return {'success': False, 'error': str(exc)}

    if result.get('success'):
        logger.info(
            "[LORA:TASK] Calibration réussie — n=%d acc_cv=%.3f r2=%.3f biais %.4f→%.4f export=%s",
            result.get('n_samples', 0),
            result.get('accuracy_cv', 0),
            result.get('r2_tension', 0),
            result.get('bias_before', 0),
            result.get('bias_after', 0),
            result.get('export_path', '—'),
        )
        # Invalider le cache mémoire pour que le prochain appel recharge le pickle
        try:
            from Flask.oracle import lora_trainer
            lora_trainer._CALIB_CACHE = None
        except Exception:
            pass
    else:
        logger.info("[LORA:TASK] Calibration non lancée : %s", result.get('reason', result.get('error')))

    return result


# ──────────────────────────────────────────────────────────────────────────────
# Route de déclenchement manuel (appelée depuis oracle/routes.py)
# ──────────────────────────────────────────────────────────────────────────────

def trigger_lora_calibrate(force: bool = False) -> dict:
    """Lance la calibration en arrière-plan et retourne le task_id."""
    try:
        task = lora_calibrate.apply_async(kwargs={'force': force}, queue='llm')
        return {'success': True, 'task_id': task.id}
    except Exception as e:
        logger.error("[LORA:TRIGGER] %s", e)
        return {'success': False, 'error': str(e)}
