# Flask/oracle/fusion_engine.py
"""
P2 — Moteur de Fusion Dempster-Shafer
Combine les cinq domaines (économique, approvisionnement, politique, émotionnel, théorie des jeux) → score de tension
global avec intervalles de croyance, détection corroboration / contradiction.

Absence (audit, addendum 58) : un domaine absent (composite None) entre comme ignorance totale (masse entière sur Θ,
élément neutre de la combinaison) et ne compte ni dans le niveau de tension ni dans les motifs. Un domaine
partiellement couvert est affaibli en proportion : fiabilité = poids relatif × couverture. Aucun domaine mesuré : la
fusion le dit (`available: False`), sans tension ni croyance.
"""

import logging
from typing import Dict, List, Optional, Tuple

from .dempster_shafer import (
    signal_to_mass, discount, combine_multiple, tension_score_from_mass,
    epistemic_envelope, THETA,
)
from .components import DOMAINS, METHOD
from .oracle_db import DEFAULT_WEIGHTS, get_forecast_source_weights

logger = logging.getLogger(__name__)

# Incertitude de base par domaine — PLANCHER a precision parfaite (P4=1.0).
# Ces valeurs ne sont PAS l'incertitude reelle : _get_adaptive_uncertainty()
# les ajuste a chaque cycle selon la precision historique de chaque domaine.
# Domaine imprecis → incertitude monte (jusqu'a 2x base).
# Domaine precis  → incertitude reste au plancher.
# Le discounting Shafer preserve ensuite cette incertitude dans la combinaison
# (l'ancienne replication x8 l'ecrasait a ~0).
_BASE_UNCERTAINTY = {
    'economic':    0.18,   # indicateurs macro : latence + revisions
    'supply':      0.18,   # flux physiques : cadences et couvertures inégales (AIS, ports, fret)
    'political':   0.15,   # evenements : quantification difficile
    'emotional':   0.22,   # signaux sociaux : bruit eleve
    'game_theory': 0.20,   # equilibres : constructions theoriques
}

# Fiabilite maximale d'un domaine (plafond pour le discounting Shafer).
# Meme le domaine le mieux pondere ne devrait pas etre traite comme
# totalement fiable — il ne voit qu'une facette du systeme.
_MAX_RELIABILITY = 0.80


def _get_adaptive_uncertainty() -> Dict[str, float]:
    """Ajuste l'incertitude DS par domaine selon la precision historique.

    Domaine precis (precision ~1.0) → incertitude reduite (serrer l'intervalle).
    Domaine imprecis (precision ~0.5) → incertitude augmentee (elargir).
    Formule : base * (2 - domain_precision)  [precision=1→base, precision=0.5→1.5*base]
    Fallback aux constantes _BASE_UNCERTAINTY si pas d'historique.
    """
    try:
        from Flask.utils.redis_cache import redis_get
        weights = redis_get('oracle:source_weights')
        if not weights or 'avg_precision' not in weights:
            return dict(_BASE_UNCERTAINTY)

        # Précisions mesurées sous la méthode en cours seulement (une précision d'avant la bascule ne dit rien des
        # composantes actuelles) ; un domaine sans précision garde son incertitude de base
        if weights.get('method') != METHOD:
            return dict(_BASE_UNCERTAINTY)
        avg = weights['avg_precision']
        result = dict(_BASE_UNCERTAINTY)
        for domain in DOMAINS:
            base = _BASE_UNCERTAINTY[domain]
            prec = avg.get(domain)
            if prec is None:
                continue
            # precision 1.0 → facteur 1.0 (incertitude minimale)
            # precision 0.5 → facteur 1.5 (incertitude 50% plus large)
            # precision 0.0 → facteur 2.0 (incertitude doublee)
            factor = max(0.8, 2.0 - prec)
            result[domain] = round(min(0.45, base * factor), 3)

        # ── GT ignorance → elargir incertitudes pol/eco ──────────────────
        # Quand les acteurs strategiques sont imprevisibles (haute ignorance DS
        # dans Game Theory), les signaux politiques et economiques deviennent
        # moins fiables — elargir leurs intervalles DS.
        try:
            gt_agg_ign = redis_get('game_theory:aggregate:ignorance')
            if gt_agg_ign is not None and float(gt_agg_ign) > 0.30:
                gt_ign = float(gt_agg_ign)
                result['political'] = round(min(0.45, result['political'] * (1 + gt_ign * 0.3)), 3)
                result['economic']  = round(min(0.45, result['economic']  * (1 + gt_ign * 0.15)), 3)
                logger.debug("[ORACLE:P2] GT ignorance=%.2f → pol_u=%.3f eco_u=%.3f",
                             gt_ign, result['political'], result['economic'])
        except Exception:
            pass

        return result
    except Exception:
        return dict(_BASE_UNCERTAINTY)

# Seuils de détection corroboration / contradiction
_CORROBORATION_DELTA = 0.15  # deux domaines convergent si |s1 - s2| < seuil
_CONTRADICTION_DELTA = 0.30  # deux domaines contradictoires si |s1 - s2| > seuil


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _domain_label(key: str) -> str:
    labels = {
        'economic': 'économique',
        'supply': 'flux et approvisionnement',
        'political': 'politique',
        'emotional': 'émotionnel / social',
        'game_theory': 'théorie des jeux',
    }
    return labels.get(key, key)


def _tension_label(score: Optional[float]) -> str:
    if score is None: return 'Non disponible'
    if score >= 0.75: return 'Critique'
    if score >= 0.55: return 'Élevée'
    if score >= 0.40: return 'Modérée'
    if score >= 0.25: return 'Basse'
    return 'Très basse'


def _tension_color(score: Optional[float]) -> str:
    if score is None: return '#94a3b8'
    if score >= 0.75: return '#ef4444'
    if score >= 0.55: return '#f97316'
    if score >= 0.40: return '#eab308'
    if score >= 0.25: return '#22c55e'
    return '#86efac'


# ──────────────────────────────────────────────────────────────────────────────
# Détection corroboration / contradiction
# ──────────────────────────────────────────────────────────────────────────────

def _detect_patterns(composites: Dict[str, float]) -> Tuple[List[str], List[str]]:
    """
    Analyse les scores composites des domaines mesurés (les absents sont écartés en amont).
    Retourne (corroborations, contradictions) sous forme de phrases descriptives.
    """
    corroborations = []
    contradictions = []

    domains = list(composites.keys())
    for i in range(len(domains)):
        for j in range(i + 1, len(domains)):
            d1, d2 = domains[i], domains[j]
            s1, s2 = composites[d1], composites[d2]
            delta = abs(s1 - s2)

            if delta < _CORROBORATION_DELTA:
                # Les deux signaux convergent
                level = _tension_label((s1 + s2) / 2)
                corroborations.append(
                    f"Signaux {_domain_label(d1)} et {_domain_label(d2)} convergent "
                    f"vers tension {level.lower()} ({s1:.2f}/{s2:.2f})"
                )
            elif delta > _CONTRADICTION_DELTA:
                high_d = d1 if s1 > s2 else d2
                low_d  = d2 if s1 > s2 else d1
                contradictions.append(
                    f"Signal {_domain_label(high_d)} (tension: {max(s1,s2):.2f}) "
                    f"contredit {_domain_label(low_d)} ({min(s1,s2):.2f})"
                )

    return corroborations, contradictions


# ──────────────────────────────────────────────────────────────────────────────
# Moteur de fusion principal
# ──────────────────────────────────────────────────────────────────────────────

class FusionEngine:
    """
    Combine les cinq domaines via Dempster-Shafer.
    Pondération dynamique depuis l'historique des prévisions (P4).
    """

    def __init__(self):
        self._weights_cache = None
        self._weights_ts    = 0

    def _get_weights(self) -> Dict[str, float]:
        """Charge les poids de fiabilité depuis oracle_db (mis en cache 1h)."""
        import time
        now = time.time()
        if self._weights_cache is None or (now - self._weights_ts) > 3600:
            try:
                self._weights_cache = get_forecast_source_weights()
            except Exception:
                self._weights_cache = dict(DEFAULT_WEIGHTS)
            self._weights_ts = now
        return self._weights_cache

    def fuse(self, snapshot: dict) -> dict:
        """
        Fusionne un snapshot (sortie de SignalExtractor.extract()).
        Retourne tension_score (None si aucun domaine mesuré), confiance, croyances, corroborations, etc.
        """
        scores: Dict[str, Optional[float]] = {}
        coverage: Dict[str, float] = {}
        for d in DOMAINS:
            dom = snapshot.get(d) or {}
            scores[d] = dom.get('composite')
            cov = dom.get('coverage')
            if cov is None:
                cov = (snapshot.get('coverage') or {}).get(d)
            # Un composite publié sans couverture (forme antérieure) est lu comme entièrement couvert
            coverage[d] = 0.0 if scores[d] is None else (1.0 if cov is None else max(0.0, min(1.0, float(cov))))
        measured = [d for d in DOMAINS if scores[d] is not None]

        weights = self._get_weights()
        uncertainty = _get_adaptive_uncertainty()

        # ── Pondération par affaiblissement (Shafer 1976) ────────────────────
        # Chaque domaine est affaibli selon son poids relatif et sa couverture : un domaine de poids faible ou mal
        # couvert transfère sa masse vers Θ (ignorance). Aucun domaine n'est traité comme totalement fiable.
        w = {d: max(0.1, float(weights.get(d, DEFAULT_WEIGHTS[d]))) for d in DOMAINS}
        max_w = max(w.values())
        reliability = {d: round(min(_MAX_RELIABILITY, w[d] / max_w) * coverage[d], 4) for d in DOMAINS}

        masses = []
        for d in DOMAINS:
            if scores[d] is None:
                masses.append({THETA: 1.0})                      # absent : ignorance totale
            else:
                masses.append(discount(signal_to_mass(scores[d], uncertainty[d]), reliability[d]))

        effective = {d: w[d] * coverage[d] for d in measured}
        total_eff = sum(effective.values())
        base = {
            'timestamp':      snapshot.get('timestamp'),
            'data_quality':   snapshot.get('data_quality'),
            'domain_scores':  scores,
            'domain_coverage': coverage,
            'domain_weights': {d: round(effective[d] / total_eff, 3) if d in effective and total_eff else 0.0
                               for d in DOMAINS},
            'domain_reliability': reliability,
            'domains_measured': measured,
            'sources_used':   snapshot.get('sources_used', []),
        }

        if not measured or not total_eff:
            logger.warning('[ORACLE:P2] Aucun domaine mesuré : fusion non disponible')
            return {**base, 'available': False, 'tension_score': None, 'raw_tension': None,
                    'bias_corrected': False, 'tension_label': _tension_label(None),
                    'tension_color': _tension_color(None), 'confidence': None,
                    'ds_bel_tension': None, 'ds_pl_tension': None, 'ds_bel_stable': None, 'ds_pl_stable': None,
                    'corroborations': [], 'contradictions': [], 'epistemic': {}, 'conflict_k': None}

        # ── Combinaison DS ─────────────────────────────────────────────────────
        combined_mass, conflict_k = combine_multiple(masses)
        ds_result = tension_score_from_mass(combined_mass)

        # ── Enveloppe epistemique (plage de lecture DS) ────────────────────
        envelope = epistemic_envelope(combined_mass)
        gt_nash_dev = (snapshot.get('game_theory') or {}).get('nash_deviation_max')
        ign_width = envelope['plage_de_lecture']['width']
        envelope['gt_correction'] = {
            'nash_deviation':  round(gt_nash_dev, 4) if gt_nash_dev is not None else None,
            'bounded_by_ds':   envelope['bel_tension'] <= ds_result['tension_score'] <= envelope['pl_tension'],
            'deviation_ratio': round(gt_nash_dev / max(ign_width, 0.01), 4) if gt_nash_dev is not None else None,
        }

        # ── Détection patterns (domaines mesurés) ──────────────────────────────
        corroborations, contradictions = _detect_patterns({d: scores[d] for d in measured})

        # ── Score de tension : moyenne pondérée des composites mesurés ─────────
        # (le cadre DS HAUSSE/STABLE/BAISSE donne la confiance et les croyances ; les composites donnent le niveau,
        #  0,5 étant le niveau habituel de chaque source)
        raw_tension = round(max(0.0, min(1.0, sum(effective[d] * scores[d] for d in measured) / total_eff)), 4)

        # ── Correction de biais via calibration (P5), entraînée sous la méthode en cours seulement ─────────
        from .lora_trainer import correct_tension
        tension = correct_tension(raw_tension)
        bias_applied = (tension != raw_tension)
        if bias_applied:
            logger.info("[ORACLE:P2] Correction biais: brut=%.3f → corrigé=%.3f", raw_tension, tension)

        result = {
            **base,
            'available':        True,
            'tension_score':    tension,
            'raw_tension':      raw_tension,
            'bias_corrected':   bias_applied,
            'tension_label':    _tension_label(tension),
            'tension_color':    _tension_color(tension),
            'confidence':       ds_result['confidence'],

            # Résultats DS
            'ds_bel_tension':    ds_result['bel_hausse'],
            'ds_pl_tension':     ds_result['pl_hausse'],
            'ds_bel_stable':     ds_result['bel_stable'],
            'ds_pl_stable':      ds_result['pl_stable'],

            # Patterns
            'corroborations': corroborations,
            'contradictions': contradictions,

            # Enveloppe epistemique
            'epistemic': envelope,

            # Conflit K cumulatif (cohérence inter-sources)
            'conflict_k': conflict_k,
        }

        logger.info(
            "[ORACLE:P2] Fusion DS — %d/%d domaines, tension=%.3f conf=%.3f [Bel=%.3f Pl=%.3f] K=%.3f corr=%d "
            "contra=%d", len(measured), len(DOMAINS), tension, ds_result['confidence'],
            ds_result['bel_hausse'], ds_result['pl_hausse'], conflict_k, len(corroborations), len(contradictions))
        return result
