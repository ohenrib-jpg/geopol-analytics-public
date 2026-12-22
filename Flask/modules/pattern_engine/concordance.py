"""
Flask/modules/pattern_engine/concordance.py
Calcule la concordance entre la situation courante et les templates valides.

v2 (audit du 16/10/2026, P1) : ressemblance par distance masquée. Le cosinus de la v1 ne voyait que la « forme » d'un
vecteur ([0,2]*25 et [0,8]*25 lui étaient identiques) et lisait les dimensions manquantes comme 0,5. La distance ne
compte que les dimensions mesurées dans les deux vecteurs, et la comparaison n'a lieu que si ces dimensions communes
pèsent assez. Seuls les modèles v2 sont comparés ; l'injection reste suspendue tant qu'un modèle ne repose pas sur
assez de chaînes validées sur des données justes (décision du 17/10/2026).
"""

import json
import logging
from datetime import datetime

from .models import (
    DIM_WEIGHTS, ENGINE_VERSION, FEATURE_DIM, INJECTION_MIN_CHAINS, INJECTION_MIN_COVERAGE, INJECTION_MIN_SCORE,
    MIN_COVERAGE, PATTERN_TYPES, REDIS_CONCORDANCE_LATEST, REDIS_STATS, coverage, pad_vector,
)

logger = logging.getLogger(__name__)


def masked_similarity(a, b, weights=None):
    """(ressemblance, couverture commune) : 1 − écart absolu moyen pondéré sur les dimensions mesurées dans les deux
    vecteurs (valeurs normalisées 0-1) ; couverture = poids de ces dimensions / poids total. (None, couverture) si
    aucune dimension commune."""
    weights = weights or DIM_WEIGHTS
    n = min(len(a or ()), len(b or ()), len(weights))
    total = sum(weights[:n]) or 1.0
    pairs = [(a[i], b[i], weights[i]) for i in range(n) if a[i] is not None and b[i] is not None]
    shared = sum(w for _, _, w in pairs)
    if not pairs:
        return None, 0.0
    distance = sum(w * abs(x - y) for x, y, w in pairs) / shared
    return round(1.0 - distance, 4), round(shared / total, 4)


def _parse_pg_array(val):
    """Parse un FLOAT[] PostgreSQL (liste, ou texte '{0.1,NULL,...}') ; NULL → None."""
    if isinstance(val, (list, tuple)):
        return [None if v is None else float(v) for v in val]
    if isinstance(val, str):
        out = []
        for x in val.strip('{}').split(','):
            x = x.strip()
            if not x:
                continue
            try:
                out.append(None if x.upper() == 'NULL' else float(x))
            except ValueError:
                return []
        return out
    return []


def _json(val):
    if isinstance(val, dict):
        return val
    try:
        return json.loads(val or '{}')
    except (TypeError, ValueError):
        return {}


def _cache(redis_conn, result):
    if redis_conn:
        try:
            from Flask.utils.redis_cache import redis_set
            redis_set(REDIS_CONCORDANCE_LATEST, result, ttl=1800)
        except Exception:
            pass
    return result


def compute_concordance(current_vector, db_manager, redis_conn=None):
    """
    Compare le vecteur courant aux modèles v2.
    concordance = 0,5 × ressemblance + 0,3 × régularité de la suite (hit_rate) + 0,2 × min(1, chaînes / 10)
    Injection : concordance ≥ 0,70, ≥ 3 chaînes, couverture commune ≥ 0,6, régularité mesurée.
    """
    current = pad_vector(list(current_vector or ()), FEATURE_DIM)
    base = {'engine_version': ENGINE_VERSION, 'computed_at': datetime.utcnow().isoformat(),
            'current_coverage': coverage(current), 'matches': [], 'top_concordance': None, 'top_pattern': None,
            'injection_ready': False}

    if base['current_coverage'] < MIN_COVERAGE:
        return _cache(redis_conn, {**base, 'status': 'insufficient_coverage',
                                   'reason': f"situation courante mesurée à {base['current_coverage']:.0%} "
                                             f"(minimum {MIN_COVERAGE:.0%})"})

    conn = db_manager.get_connection()
    rows = conn.execute("""
        SELECT template_id, pattern_type, avg_feature_vector,
               condition_ranges, avg_outcome, outcome_distribution,
               chain_count, avg_confidence, hit_rate, engine_version
        FROM pattern_templates
        WHERE chain_count >= 1 AND engine_version = %s
        ORDER BY chain_count DESC
    """, (ENGINE_VERSION,)).fetchall()
    templates = [t for t in rows if len(t) > 9 and t[9] == ENGINE_VERSION]     # un modèle hérité n'est jamais comparé

    if not templates:
        return _cache(redis_conn, {**base, 'status': 'reconstruction', 'total_templates': 0,
                                   'reason': 'modèles v2 en reconstruction : aucun modèle validé sur données justes'})

    matches = []
    for tpl in templates:
        template_id, pattern_type = tpl[0], tpl[1]
        avg_vector = pad_vector(_parse_pg_array(tpl[2]), FEATURE_DIM)
        chain_count = tpl[6] or 0
        hit_rate = tpl[8]

        similarity, shared = masked_similarity(current, avg_vector)
        if similarity is None or shared < MIN_COVERAGE:
            continue
        sample = min(1.0, chain_count / 10.0)
        score = 0.5 * similarity + 0.3 * (hit_rate or 0.0) + 0.2 * sample   # régularité inconnue : aucun crédit
        ready = (score >= INJECTION_MIN_SCORE and chain_count >= INJECTION_MIN_CHAINS
                 and shared >= INJECTION_MIN_COVERAGE and hit_rate is not None)

        matches.append({
            'template_id': template_id,
            'pattern_type': pattern_type,
            'pattern_label': PATTERN_TYPES.get(pattern_type, pattern_type),
            'concordance_score': round(score, 4),
            'similarity': similarity,
            'shared_coverage': shared,
            'chain_count': chain_count,
            'hit_rate': hit_rate,
            'avg_confidence': round(tpl[7], 3) if tpl[7] is not None else None,
            'avg_outcome': _json(tpl[4]),
            'outcome_distribution': _json(tpl[5]),
            'condition_ranges': _json(tpl[3]),
            'injection_ready': ready,
        })

    matches.sort(key=lambda m: m['concordance_score'], reverse=True)
    top = matches[:5]
    return _cache(redis_conn, {
        **base,
        'status': 'ok' if top else 'no_comparable_template',
        'total_templates': len(templates),
        'matches': top,
        'top_concordance': top[0]['concordance_score'] if top else None,
        'top_pattern': top[0]['pattern_type'] if top else None,
        'injection_ready': bool(top and top[0]['injection_ready']),
    })


def update_stats(db_manager, redis_conn=None):
    """Met a jour les stats globales en Redis (v2 et héritées séparément)."""
    try:
        conn = db_manager.get_connection()

        def count(table, where=''):
            # table et filtre sont des constantes du module, jamais une entrée extérieure
            return conn.execute(f"SELECT COUNT(*) FROM {table} {where}").fetchone()[0]   # nosec B608

        v2 = f"WHERE engine_version = {int(ENGINE_VERSION)}"
        stats = {
            'engine_version': ENGINE_VERSION,
            'total_snapshots': count('causal_snapshots', v2),
            'pending_snapshots': count('causal_snapshots', v2 + " AND resolution_status = 'pending'"),
            'total_chains': count('validated_chains', v2),
            'total_templates': count('pattern_templates', v2),
            'legacy': {
                'snapshots': count('causal_snapshots', 'WHERE engine_version < 2'),
                'chains': count('validated_chains', 'WHERE engine_version < 2'),
                'templates': count('pattern_templates', 'WHERE engine_version < 2'),
                'note': 'hérité v1 : lectures fausses, exclu des modèles et des injections',
            },
            'updated_at': datetime.utcnow().isoformat(),
        }

        if redis_conn:
            from Flask.utils.redis_cache import redis_set
            redis_set(REDIS_STATS, stats, ttl=86400)

        return stats
    except Exception as e:
        logger.error("[PATTERN_ENGINE] update_stats error: %s", e)
        return {}
