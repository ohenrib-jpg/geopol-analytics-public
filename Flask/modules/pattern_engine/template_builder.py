"""
Flask/modules/pattern_engine/template_builder.py
Agrege les validated_chains par pattern_type en templates (centroides).
Beat /24h — rebuild_templates.

v2 (audit du 16/10/2026, P1) : seules les chaînes v2 (photographie et suite mesurées sur données justes) entrent dans un
modèle ; le centroïde est masqué (une dimension n'y figure que si elle est mesurée dans au moins la moitié des
chaînes) ; la régularité de la suite (hit_rate) est mesurée au lieu de rester à 0. Les modèles hérités ne sont ni
modifiés ni utilisés.
"""

import json
import logging
import math
import uuid

from .concordance import _parse_pg_array
from .models import ENGINE_VERSION, FEATURE_DIM, coverage, pad_vector

logger = logging.getLogger(__name__)


def _percentiles(values, percentiles=(25, 50, 75)):
    """Calcule les percentiles d'une liste de valeurs."""
    if not values:
        return {f'p{p}': None for p in percentiles}
    s = sorted(values)
    result = {}
    for p in percentiles:
        idx = (p / 100) * (len(s) - 1)
        lo = int(math.floor(idx))
        hi = int(math.ceil(idx))
        if lo == hi:
            result[f'p{p}'] = round(s[lo], 3)
        else:
            result[f'p{p}'] = round(s[lo] + (s[hi] - s[lo]) * (idx - lo), 3)
    return result


def masked_centroid(vectors, min_share=0.5):
    """Moyenne par dimension des seules valeurs mesurées ; None si la dimension est mesurée dans moins de
    `min_share` des vecteurs."""
    if not vectors:
        return [None] * FEATURE_DIM
    out = []
    for i in range(FEATURE_DIM):
        vals = [v[i] for v in vectors if v[i] is not None]
        out.append(round(sum(vals) / len(vals), 6) if vals and len(vals) >= min_share * len(vectors) else None)
    return out


def outcome_regularity(changes):
    """Part des suites de même signe que la suite médiane (régularité du motif) ; None sans suite mesurée ou si la
    médiane est nulle."""
    if not changes:
        return None
    median = _percentiles(changes, (50,))['p50']
    if not median:
        return None
    return round(sum(1 for c in changes if c * median > 0) / len(changes), 3)


def rebuild_templates(db_manager):
    """
    Reconstruit les pattern_templates v2 a partir des validated_chains v2.
    Retourne le nombre de templates crees/mis a jour.
    """
    conn = db_manager.get_connection()
    updated = 0

    types_rows = conn.execute(
        "SELECT pattern_type, COUNT(*) FROM validated_chains WHERE engine_version = %s GROUP BY pattern_type",
        (ENGINE_VERSION,)
    ).fetchall()

    for type_row in types_rows:
        pattern_type = type_row[0]
        chain_count = type_row[1]
        if chain_count < 1:
            continue

        chains = conn.execute("""
            SELECT vc.chain_id, vc.confidence, vc.horizon_days,
                   cs.feature_vector, cs.bed_score, cs.vix_value, cs.carry_score,
                   cs.cascade_score, cs.lsi_score, cs.breadth_score,
                   cs.refuge_score, cs.hhi_score, cs.fng_score, cs.energy_risk,
                   co.spy_change_pct, co.vix_change, co.gold_change_pct, co.btc_change_pct,
                   cs.gold_trend_gap, cs.btc_trend_gap, cs.per_forward_spread,
                   cs.gold_rate_correlation, cs.sector_rotation_score,
                   cs.sox_trend_gap, cs.bdi_change_5d
            FROM validated_chains vc
            JOIN causal_snapshots cs ON cs.snapshot_id = vc.snapshot_id
            JOIN causal_outcomes co ON co.id = vc.outcome_id
            WHERE vc.pattern_type = %s AND vc.engine_version = %s AND cs.engine_version = %s
            ORDER BY vc.created_at DESC
            LIMIT 100
        """, (pattern_type, ENGINE_VERSION, ENGINE_VERSION)).fetchall()

        vectors = [pad_vector(v, FEATURE_DIM) for v in (_parse_pg_array(ch[3]) for ch in chains) if v]
        if not vectors:
            continue
        avg_vector = masked_centroid(vectors)

        signal_idx_map = [
            ('bed_score', 4), ('vix_value', 5), ('carry_score', 6),
            ('cascade_score', 7), ('lsi_score', 8), ('breadth_score', 9),
            ('refuge_score', 10), ('hhi_score', 11), ('fng_score', 12),
            ('energy_risk', 13),
            ('gold_trend_gap', 18), ('btc_trend_gap', 19), ('per_forward_spread', 20),
            ('gold_rate_correlation', 21), ('sector_rotation_score', 22),
            ('sox_trend_gap', 23), ('bdi_change_5d', 24),
        ]
        condition_ranges = {}
        for name, idx in signal_idx_map:
            vals = [ch[idx] for ch in chains if len(ch) > idx and ch[idx] is not None]
            if vals:
                condition_ranges[name] = {
                    'min': round(min(vals), 2),
                    'max': round(max(vals), 2),
                    'avg': round(sum(vals) / len(vals), 2),
                    'n': len(vals),
                }

        spy_changes = [ch[14] for ch in chains if ch[14] is not None]
        vix_changes = [ch[15] for ch in chains if ch[15] is not None]
        gold_changes = [ch[16] for ch in chains if ch[16] is not None]
        btc_changes = [ch[17] for ch in chains if ch[17] is not None]

        avg_outcome = {}
        for name, vals in (('spy_change', spy_changes), ('vix_change', vix_changes),
                           ('gold_change', gold_changes), ('btc_change', btc_changes)):
            if vals:
                avg_outcome[name] = round(sum(vals) / len(vals), 2)
        avg_horizon = [ch[2] for ch in chains if ch[2]]
        if avg_horizon:
            avg_outcome['horizon'] = round(sum(avg_horizon) / len(avg_horizon), 1)

        outcome_distribution = {
            'spy_change': _percentiles(spy_changes),
            'vix_change': _percentiles(vix_changes),
            'gold_change': _percentiles(gold_changes),
        }
        confidences = [ch[1] for ch in chains if ch[1] is not None]
        avg_confidence = round(sum(confidences) / len(confidences), 3) if confidences else None
        hit_rate = outcome_regularity(spy_changes)
        values = (avg_vector, json.dumps(condition_ranges), json.dumps(avg_outcome), json.dumps(outcome_distribution),
                  chain_count, avg_confidence, hit_rate, coverage(avg_vector))

        existing = conn.execute(
            "SELECT template_id FROM pattern_templates WHERE pattern_type = %s AND engine_version = %s",
            (pattern_type, ENGINE_VERSION)
        ).fetchone()
        if existing:
            conn.execute("""
                UPDATE pattern_templates SET
                    avg_feature_vector = %s::float8[], condition_ranges = %s, avg_outcome = %s, outcome_distribution = %s,
                    chain_count = %s, avg_confidence = %s, hit_rate = %s, coverage = %s, updated_at = NOW()
                WHERE pattern_type = %s AND engine_version = %s
            """, values + (pattern_type, ENGINE_VERSION))
        else:
            conn.execute("""
                INSERT INTO pattern_templates (
                    avg_feature_vector, condition_ranges, avg_outcome, outcome_distribution,
                    chain_count, avg_confidence, hit_rate, coverage, template_id, pattern_type, engine_version
                ) VALUES (%s::float8[], %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, values + (f"tpl_{uuid.uuid4().hex[:12]}", pattern_type, ENGINE_VERSION))

        conn.commit()
        updated += 1
        logger.info("[PATTERN_ENGINE] Template v2 %s: %d chaînes, régularité=%s", pattern_type, chain_count, hit_rate)

    return updated
