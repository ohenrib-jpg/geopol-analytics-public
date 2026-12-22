"""
Trade-Bot P0 — Boucle d'apprentissage causale.

Referme la boucle : les outcomes (WIN/LOSS/NEUTRAL) des recommandations
sont reinjectes dans la fiabilite des chaines causales Archiviste.

Modele : Beta(a, b) avec decroissance temporelle.
- WIN  → a += 1 * decay
- LOSS → b += 1 * decay
- NEUTRAL → a += 0.5 * decay, b += 0.5 * decay (demi-preuve)

Demi-vie : une chaine validee il y a 6 mois pese moitie moins
qu'une chaine validee hier.
"""

import json
import logging
import math
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Parametres ────────────────────────────────────────────────────────────────

HALF_LIFE_DAYS = 180.0    # demi-vie de la decroissance temporelle
PRIOR = (1.0, 1.0)       # prior Beta(1,1) = distribution uniforme (ignorance)

# Seuils de fiabilite pour classification
RELIABILITY_DECISIVE = 0.70    # chaine decisive = decision algo possible
RELIABILITY_MODERATE = 0.50    # chaine moderee = information utile
RELIABILITY_WEAK = 0.35        # chaine faible = a surveiller
MAX_CONFLICT_RATIO = 0.30      # au-dela = chaines ambigues


def update_chain_reliability(db, chain_id: str, outcome: str,
                             recommendation_age_days: float = 0.0) -> float:
    """Met a jour la fiabilite bayesienne d'une chaine causale.

    Args:
        db: db_manager PostgreSQL
        chain_id: identifiant stable de la chaine
        outcome: 'WIN', 'LOSS', ou 'NEUTRAL'
        recommendation_age_days: age de la recommandation en jours
            (pour le decay sur l'evidence, pas sur la chaine)

    Returns:
        Nouvelle fiabilite Beta (0.0-1.0)
    """
    # Decay sur l'evidence : une evaluation faite longtemps apres la reco
    # pese moins (le marche a pu changer pour d'autres raisons)
    evidence_decay = 0.5 ** (recommendation_age_days / HALF_LIFE_DAYS)

    # Lire l'etat courant
    rows = db.execute_query(
        """SELECT validations, invalidations, total_outcomes, updated_at
           FROM tradebot_causal_reliability
           WHERE chain_id = %s""",
        (chain_id,)
    )

    if rows:
        a = float(rows[0].get('validations', PRIOR[0]))
        b = float(rows[0].get('invalidations', PRIOR[1]))
        total = int(rows[0].get('total_outcomes', 0))
    else:
        a, b = PRIOR
        total = 0

    # Appliquer le decay global sur les anciennes observations
    # (les anciens a et b perdent du poids avec le temps)
    if total > 0:
        updated_at = rows[0].get('updated_at') if rows else None
        if updated_at:
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=timezone.utc)
            elapsed_days = (datetime.now(timezone.utc) - updated_at).total_seconds() / 86400.0
        else:
            elapsed_days = 30.0  # fallback si pas de timestamp
        existing_decay = 0.5 ** (elapsed_days / HALF_LIFE_DAYS)
        a = max(PRIOR[0], a * existing_decay)
        b = max(PRIOR[1], b * existing_decay)

    # Ajouter la nouvelle evidence
    if outcome == 'WIN':
        a += 1.0 * evidence_decay
    elif outcome == 'LOSS':
        b += 1.0 * evidence_decay
    else:  # NEUTRAL
        a += 0.5 * evidence_decay
        b += 0.5 * evidence_decay

    total += 1
    reliability = a / (a + b)

    # Upsert en PG
    db.execute_update("""
        INSERT INTO tradebot_causal_reliability
            (chain_id, validations, invalidations, reliability,
             total_outcomes, last_outcome, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, NOW())
        ON CONFLICT (chain_id) DO UPDATE SET
            validations = EXCLUDED.validations,
            invalidations = EXCLUDED.invalidations,
            reliability = EXCLUDED.reliability,
            total_outcomes = EXCLUDED.total_outcomes,
            last_outcome = EXCLUDED.last_outcome,
            updated_at = NOW()
    """, (chain_id, round(a, 4), round(b, 4), round(reliability, 4),
          total, outcome))

    logger.info(
        "[CAUSAL] %s: %s → reliability=%.3f (a=%.2f, b=%.2f, n=%d, decay=%.3f)",
        chain_id, outcome, reliability, a, b, total, evidence_decay
    )

    return reliability


def get_chain_reliability(db, chain_id: str) -> Optional[float]:
    """Lit la fiabilite d'une chaine causale."""
    rows = db.execute_query(
        "SELECT reliability FROM tradebot_causal_reliability WHERE chain_id = %s",
        (chain_id,)
    )
    if rows:
        return float(rows[0].get('reliability', 0.5))
    return None


def get_chains_reliability_batch(db, chain_ids: List[str]) -> Dict[str, float]:
    """Lit la fiabilite de plusieurs chaines en un seul query."""
    if not chain_ids:
        return {}

    rows = db.execute_query(
        "SELECT chain_id, reliability FROM tradebot_causal_reliability WHERE chain_id = ANY(%s)",
        (list(chain_ids),)
    ) or []

    return {r['chain_id']: float(r['reliability']) for r in rows}


def assess_chains_with_reliability(chains: List[dict],
                                   reliability_map: Dict[str, float]) -> dict:
    """Evalue les chaines causales avec fiabilite bayesienne.

    Remplace le simple avg_conf > 0.7 par un score pondere
    par la fiabilite apprise.

    Returns:
        {
            'signal': 'strong' | 'moderate' | 'weak' | 'neutral',
            'relevant_chains': int,
            'avg_reliability': float,
            'min_reliability': float,
            'conflict_ratio': float,
            'decisive': bool,  # True si la chaine peut eviter le LLM
            'chains': list,
        }
    """
    if not chains:
        return {
            'signal': 'neutral',
            'relevant_chains': 0,
            'avg_reliability': 0.0,
            'min_reliability': 0.0,
            'conflict_ratio': 1.0,
            'decisive': False,
            'chains': [],
        }

    # Enrichir chaque chaine avec sa fiabilite apprise
    for chain in chains:
        cid = chain.get('chain_id', '')
        if cid and cid in reliability_map:
            chain['reliability'] = reliability_map[cid]
        else:
            # Fallback sur confidence_score de l'Archiviste
            chain['reliability'] = chain.get('confidence_score', 0.5)

    reliabilities = [c['reliability'] for c in chains]
    min_rel = min(reliabilities)
    avg_rel = sum(reliabilities) / len(reliabilities)
    conflicts = sum(1 for r in reliabilities if r < RELIABILITY_MODERATE)
    conflict_ratio = conflicts / len(reliabilities) if reliabilities else 1.0

    # Classification
    if avg_rel >= RELIABILITY_DECISIVE and conflict_ratio <= MAX_CONFLICT_RATIO:
        signal = 'strong'
    elif avg_rel >= RELIABILITY_MODERATE:
        signal = 'moderate'
    elif avg_rel >= RELIABILITY_WEAK:
        signal = 'weak'
    else:
        signal = 'neutral'

    # Decisive = la chaine peut piloter une decision algo sans LLM
    decisive = (
        signal == 'strong'
        and min_rel >= RELIABILITY_DECISIVE
        and conflict_ratio <= MAX_CONFLICT_RATIO
    )

    return {
        'signal': signal,
        'relevant_chains': len(chains),
        'avg_reliability': round(avg_rel, 3),
        'min_reliability': round(min_rel, 3),
        'conflict_ratio': round(conflict_ratio, 3),
        'decisive': decisive,
        'chains': chains[:5],
    }


def get_reliability_stats(db) -> dict:
    """Stats agregees pour le dashboard."""
    rows = db.execute_query("""
        SELECT COUNT(*) as total,
               AVG(reliability) as avg_reliability,
               MIN(reliability) as min_reliability,
               MAX(reliability) as max_reliability,
               SUM(total_outcomes) as total_evaluations,
               COUNT(*) FILTER (WHERE reliability >= 0.7) as decisive_count,
               COUNT(*) FILTER (WHERE reliability < 0.5) as weak_count
        FROM tradebot_causal_reliability
    """)

    if not rows or not rows[0].get('total'):
        return {'total_chains': 0}

    r = rows[0]
    return {
        'total_chains': r.get('total', 0),
        'avg_reliability': round(float(r.get('avg_reliability', 0)), 3),
        'min_reliability': round(float(r.get('min_reliability', 0)), 3),
        'max_reliability': round(float(r.get('max_reliability', 0)), 3),
        'total_evaluations': int(r.get('total_evaluations', 0)),
        'decisive_count': int(r.get('decisive_count', 0)),
        'weak_count': int(r.get('weak_count', 0)),
    }
