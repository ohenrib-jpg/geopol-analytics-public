# Flask/oracle/lora_trainer.py
"""
P5 — Calibration statistique progressive (Oracle LoRA-inspired)
================================================================
Entraîne un modèle de correction des biais à partir des forecast_outcome.

Pourquoi pas un vrai LoRA sur Qwen ?
  Le worker Celery est limité à 10 G RAM — insuffisant pour fine-tuner un 9B.
  Ce module implémente l'équivalent fonctionnel :
    1. LogisticRegression : prédiction du scénario réalisé (opt/neu/pes)
    2. LinearRegression : correction du biais tension_prédite → tension_réelle
    3. Export JSONL des paires d'entraînement (pour vrai LoRA GPU ultérieur)

Les modèles calibrés sont sauvegardés dans instance/oracle_calibration.pkl
et chargés par FusionEngine au démarrage pour corriger les scores.

Journal : instance/lora_history.db
"""

import json
import logging
import os
import pickle
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_INSTANCE = Path(__file__).parent.parent.parent / 'instance'
CALIB_PATH = _INSTANCE / 'oracle_calibration.pkl'
HIST_DB    = _INSTANCE / 'lora_history.db'
EXPORT_DIR = _INSTANCE / 'lora_exports'


# ──────────────────────────────────────────────────────────────────────────────
# Historique des entraînements
# ──────────────────────────────────────────────────────────────────────────────

def _get_hist_conn() -> sqlite3.Connection:
    _INSTANCE.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(HIST_DB))
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS training_runs (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT    NOT NULL,
            n_samples       INTEGER NOT NULL,
            accuracy_scen   REAL,
            r2_tension      REAL,
            bias_before     REAL,
            bias_after      REAL,
            export_path     TEXT,
            notes           TEXT
        )
    """)
    conn.commit()
    return conn


def _last_training_n() -> int:
    """Retourne le nombre d'échantillons lors du dernier entraînement."""
    try:
        conn = _get_hist_conn()
        row = conn.execute(
            "SELECT n_samples FROM training_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.close()
        return row['n_samples'] if row else 0
    except Exception:
        return 0


# ──────────────────────────────────────────────────────────────────────────────
# Extraction des données d'entraînement
# ──────────────────────────────────────────────────────────────────────────────

FEATURES = ('eco_composite', 'sup_composite', 'pol_composite', 'emo_composite', 'gt_composite',
            'ds_bel_tension', 'ds_pl_tension', 'confidence', 'pred_tension')
CALIB_VERSION = 2


def rows_to_samples(rows) -> tuple:
    """(X, y_scen, y_tension, écartées). Une prévision dont une entrée manque (domaine non mesuré, croyance absente)
    est écartée : aucune valeur par défaut n'entre dans l'entraînement (auparavant `or 0.5`)."""
    scen_map = {'optimiste': 0, 'neutre': 1, 'pessimiste': 2}
    X, y_scen, y_tension, skipped = [], [], [], 0
    for r in rows:
        scen = (r['scenario_realized'] or '').lower()
        feats = [r[f] for f in FEATURES]
        if scen not in scen_map or r['reality_tension'] is None or any(v is None for v in feats):
            skipped += 1
            continue
        X.append([float(v) for v in feats])
        y_scen.append(scen_map[scen])
        y_tension.append(float(r['reality_tension']))
    return X, y_scen, y_tension, skipped


def _load_training_data() -> tuple:
    """
    Paires (features, labels) des prévisions validées sous la méthode en cours (`components.METHOD`).

    Features X : composites des cinq domaines, Bel et Pl de la tension, confiance, tension prédite.
    Targets : y_scen (0=optimiste, 1=neutre, 2=pessimiste), y_tension (tension réelle observée).
    """
    from Flask.oracle.components import METHOD
    from Flask.oracle.oracle_db import get_connection

    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT
                fo.reality_tension,
                fo.scenario_realized,
                fh.tension_score      AS pred_tension,
                fh.confidence,
                fh.ds_bel_tension,
                fh.ds_pl_tension,
                sh.eco_composite, sh.sup_composite, sh.pol_composite, sh.emo_composite, sh.gt_composite
            FROM forecast_outcome fo
            JOIN forecast_history fh ON fh.id = fo.forecast_id
            JOIN signals_history sh ON sh.id = fh.signal_snapshot_id
            WHERE fo.reality_tension IS NOT NULL AND sh.method = ?
            ORDER BY fo.id ASC
        """, (METHOD,)).fetchall()
    finally:
        conn.close()

    X, y_scen, y_tension, skipped = rows_to_samples(rows)
    if skipped:
        logger.info("[LORA] %d prévision(s) écartée(s) : entrée manquante ou scénario non concluant", skipped)
    return X, y_scen, y_tension, len(X)


# ──────────────────────────────────────────────────────────────────────────────
# Entraînement
# ──────────────────────────────────────────────────────────────────────────────

def train(min_samples: int = 30, force: bool = False) -> dict:
    """
    Lance l'entraînement si suffisamment de données nouvelles.

    Retourne un dict avec les métriques et le chemin du fichier exporté.
    """
    try:
        from sklearn.linear_model import LogisticRegression, LinearRegression
        from sklearn.preprocessing import StandardScaler
        from sklearn.model_selection import cross_val_score
        import numpy as np
    except ImportError:
        logger.error("[LORA] scikit-learn non installé — pip install scikit-learn")
        return {'success': False, 'error': 'scikit-learn manquant'}

    X, y_scen, y_tension, n = _load_training_data()

    if n < min_samples:
        logger.info("[LORA] Données insuffisantes : %d < %d", n, min_samples)
        return {'success': False, 'reason': f'insufficient_data ({n}/{min_samples})'}

    # Le compte du dernier entraînement ne vaut que pour un modèle de la méthode en cours (un modèle d'avant la bascule,
    # entraîné sur plus de prévisions, bloquerait sinon tout nouvel entraînement)
    last_n = _last_training_n() if load_calibration() is not None else 0
    if not force and n < last_n + 10:
        logger.info("[LORA] Pas assez de nouveaux samples (%d total, +%d depuis dernier run)", n, n - last_n)
        return {'success': False, 'reason': 'not_enough_new_samples'}

    logger.info("[LORA] Entraînement sur %d samples", n)

    X_arr = np.array(X)
    y_s   = np.array(y_scen)
    y_t   = np.array(y_tension)

    # ── Scaler ────────────────────────────────────────────────────────────────
    scaler = StandardScaler()
    X_sc   = scaler.fit_transform(X_arr)

    # ── Régression logistique → scénario réalisé ──────────────────────────────
    unique_classes = list(set(y_s))
    calibration_status = 'active'
    if len(unique_classes) < 2 or n < 30:
        # S3.4 : Données mono-classe ou insuffisantes — NE PAS écraser le modèle
        # existant avec un DummyClassifier placebo
        logger.warning(
            "[LORA] Données insuffisantes (classes=%s, n=%d) — modèle NON sauvegardé. "
            "Requis : ≥2 classes ET ≥30 samples.",
            unique_classes, n,
        )
        calibration_status = 'insufficient_data'
        return {
            'success': False,
            'reason': f'insufficient_data (classes={len(unique_classes)}, n={n})',
            'calibration_status': calibration_status,
        }
    else:
        clf = LogisticRegression(max_iter=500, C=1.0, random_state=42,
                                 class_weight='balanced')
        clf.fit(X_sc, y_s)
        acc_cv = float(np.mean(cross_val_score(clf, X_sc, y_s, cv=min(5, n // 5 or 2),
                                               scoring='accuracy')))
        logger.info("[LORA] Précision scénario (CV) : %.3f", acc_cv)

    # ── Régression linéaire → correction biais tension ────────────────────────
    # X_bias = [predicted_tension] (dernière colonne), y = real_tension
    pred_col = FEATURES.index('pred_tension')
    pred_arr = X_arr[:, pred_col].reshape(-1, 1)
    reg      = LinearRegression()
    reg.fit(pred_arr, y_t)

    bias_before = float(np.mean(y_t - X_arr[:, pred_col]))   # biais naïf
    pred_corrected = reg.predict(pred_arr)
    bias_after  = float(np.mean(y_t - pred_corrected))  # biais résiduel

    r2 = reg.score(pred_arr, y_t)
    logger.info("[LORA] Correction tension : biais avant=%.4f → après=%.4f  R²=%.3f",
                bias_before, bias_after, r2)

    # ── Sécurité : rollback si dégradation (ignoré en cas de mono-classe) ──────
    if acc_cv < 0.20 and len(unique_classes) >= 2:
        logger.warning("[LORA] Précision trop faible (%.3f) — modèle non sauvegardé", acc_cv)
        return {'success': False, 'reason': f'accuracy_too_low ({acc_cv:.3f})', 'calibration_status': 'stale'}

    # ── Sauvegarde pickle ─────────────────────────────────────────────────────
    _INSTANCE.mkdir(exist_ok=True)
    from Flask.oracle.components import METHOD
    payload = {
        'version':     CALIB_VERSION,
        'method':      METHOD,
        'trained_at':  datetime.now().isoformat(),
        'n_samples':   n,
        'scaler':      scaler,
        'classifier':  clf,
        'bias_reg':    reg,
        'accuracy_cv': acc_cv,
        'r2_tension':  r2,
        'bias_before': bias_before,
        'bias_after':  bias_after,
    }
    with open(CALIB_PATH, 'wb') as f:
        pickle.dump(payload, f)
    logger.info("[LORA] Calibration sauvegardée → %s", CALIB_PATH)

    # ── Export JSONL (pour futur LoRA GPU) ────────────────────────────────────
    export_path = _export_jsonl(X, y_scen, y_tension, n)

    # ── Journalisation ────────────────────────────────────────────────────────
    hist_conn = _get_hist_conn()
    hist_conn.execute("""
        INSERT INTO training_runs
        (timestamp, n_samples, accuracy_scen, r2_tension, bias_before, bias_after, export_path)
        VALUES (?,?,?,?,?,?,?)
    """, (datetime.now().isoformat(), n, acc_cv, r2, bias_before, bias_after, export_path))
    hist_conn.commit()
    hist_conn.close()

    return {
        'success':     True,
        'n_samples':   n,
        'accuracy_cv': round(acc_cv, 4),
        'r2_tension':  round(r2, 4),
        'bias_before': round(bias_before, 4),
        'bias_after':  round(bias_after, 4),
        'calib_path':  str(CALIB_PATH),
        'export_path': export_path,
        'calibration_status': 'active',
    }


# ──────────────────────────────────────────────────────────────────────────────
# Export JSONL (format Alpaca — pour vrai LoRA GPU ultérieur)
# ──────────────────────────────────────────────────────────────────────────────

def _export_jsonl(X: list, y_scen: list, y_tension: list, n: int) -> Optional[str]:
    """
    Génère un dataset JSONL instruction-following pour LoRA GPU.
    Format Alpaca : {"instruction": ..., "input": ..., "output": ...}
    """
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    ts   = datetime.now().strftime('%Y%m%d_%H%M')
    path = str(EXPORT_DIR / f'oracle_lora_{ts}_n{n}.jsonl')

    scen_names = {0: 'optimiste', 1: 'neutre', 2: 'pessimiste'}

    try:
        with open(path, 'w', encoding='utf-8') as f:
            for features, scen_idx, real_t in zip(X, y_scen, y_tension):
                eco, sup, pol, emo, gt, bel, pl, conf, pred = features
                instruction = (
                    "Tu es un analyste géopolitique. "
                    "Analyse les signaux suivants et identifie le scénario qui s'est réalisé."
                )
                inp = (
                    f"Score économique={eco:.2f}, approvisionnement={sup:.2f}, politique={pol:.2f}, "
                    f"émotionnel={emo:.2f}, théorie des jeux={gt:.2f}. "
                    f"Tension prédite={pred:.2f} (Bel={bel:.2f}, Pl={pl:.2f}). "
                    f"Confiance={conf:.2f}."
                )
                out = (
                    f"Scénario réalisé : {scen_names[scen_idx]}. "
                    f"Tension observée : {real_t:.2f}."
                )
                f.write(json.dumps({'instruction': instruction,
                                    'input': inp, 'output': out},
                                   ensure_ascii=False) + '\n')
        logger.info("[LORA] Dataset JSONL exporté → %s (%d paires)", path, n)
        return path
    except Exception as e:
        logger.warning("[LORA] Export JSONL échoué : %s", e)
        return None


# ──────────────────────────────────────────────────────────────────────────────
# Inférence — chargement et utilisation du modèle calibré
# ──────────────────────────────────────────────────────────────────────────────

_CALIB_CACHE: Optional[dict] = None


def load_calibration() -> Optional[dict]:
    """Charge le modèle calibré depuis le pickle (avec cache mémoire). Un modèle entraîné sous une autre méthode
    (composites d'avant la bascule) n'est pas appliqué : il corrigerait des valeurs d'une autre échelle."""
    global _CALIB_CACHE
    if _CALIB_CACHE is not None:
        return _CALIB_CACHE
    if not CALIB_PATH.exists():
        return None
    try:
        from Flask.oracle.components import METHOD
        with open(CALIB_PATH, 'rb') as f:
            payload = pickle.load(f)
        if not isinstance(payload, dict) or payload.get('method') != METHOD:
            logger.info("[LORA] Calibration ignorée : entraînée sous la méthode %r, méthode en cours %r",
                        (payload or {}).get('method', 'legacy') if isinstance(payload, dict) else '?', METHOD)
            return None
        _CALIB_CACHE = payload
        logger.debug("[LORA] Calibration chargée (%d samples, acc=%.3f)",
                     _CALIB_CACHE.get('n_samples', 0),
                     _CALIB_CACHE.get('accuracy_cv', 0))
        return _CALIB_CACHE
    except Exception as e:
        logger.warning("[LORA] Erreur chargement calibration : %s", e)
        return None


def correct_tension(raw_tension: Optional[float]) -> Optional[float]:
    """Applique la correction de biais au score de tension brut (None reste None)."""
    if raw_tension is None:
        return None
    calib = load_calibration()
    if calib is None:
        return raw_tension
    try:
        import numpy as np
        pred = calib['bias_reg'].predict([[raw_tension]])[0]
        # Clamp 0–1
        return float(max(0.0, min(1.0, pred)))
    except Exception:
        return raw_tension


def predict_scenario(eco, sup, pol, emo, gt, bel, pl, conf, pred_tension) -> Optional[str]:
    """Prédit le scénario le plus probable selon la calibration ; None si une entrée manque."""
    feats = [eco, sup, pol, emo, gt, bel, pl, conf, pred_tension]
    if any(v is None for v in feats):
        return None
    calib = load_calibration()
    if calib is None:
        return None
    try:
        import numpy as np
        X = np.array([feats])
        X_sc = calib['scaler'].transform(X)
        idx  = calib['classifier'].predict(X_sc)[0]
        return {0: 'optimiste', 1: 'neutre', 2: 'pessimiste'}.get(idx, 'neutre')
    except Exception:
        return None


def get_calibration_stats() -> dict:
    """Retourne les métriques du dernier modèle calibré."""
    calib = load_calibration()
    if calib is None:
        return {'available': False}
    return {
        'available':   True,
        'trained_at':  calib.get('trained_at'),
        'n_samples':   calib.get('n_samples', 0),
        'accuracy_cv': calib.get('accuracy_cv'),
        'r2_tension':  calib.get('r2_tension'),
        'bias_before': calib.get('bias_before'),
        'bias_after':  calib.get('bias_after'),
    }
