"""
Flask/modules/pattern_engine/routes.py
API endpoints pour le Causal Pattern Engine.
Phase 4 : concordance, chains, templates, stats.
"""

import logging
import json
from flask import Blueprint, jsonify, request
from Flask.utils.redis_cache import redis_get

from .models import ENGINE_VERSION

logger = logging.getLogger(__name__)


def _version(value):
    """Version du moteur d'une ligne ; les lignes v1 sont marquées « hérité v1 » (lectures fausses, exclues)."""
    version = value if value is not None else 1
    return {'engine_version': version, 'legacy': version < ENGINE_VERSION,
            'label': 'hérité v1 — exclu des modèles et des injections' if version < ENGINE_VERSION else None}


def create_pattern_engine_routes(ctx):
    bp = Blueprint('pattern_engine', __name__, url_prefix='/api/patterns')

    @bp.route('/concordance')
    def get_concordance():
        """Retourne la concordance courante avec les templates valides."""
        data = redis_get('pattern:concordance:latest')
        if not data:
            return jsonify({'status': 'no_data', 'matches': []})
        return jsonify(data)

    @bp.route('/analogues')
    def get_analogues():
        """Analogues historiques de la situation du jour dans l'espace de marché (P1 phase 2). Consultation seule :
        aucun module ne les lit, l'injection reste suspendue jusqu'à preuve."""
        data = redis_get('pattern:analogues:latest')
        if not data:
            return jsonify({'status': 'no_data', 'reason': 'pas encore calculé (tâche refresh_market_analogues)'})
        return jsonify(data)

    @bp.route('/analogues/evaluation')
    def get_analogues_evaluation():
        """Dernière évaluation glissante des analogues contre la référence naïve (climatologie)."""
        data = redis_get('pattern:analogues:evaluation')
        if not data:
            return jsonify({'status': 'no_data', 'reason': 'aucune évaluation encore (dimanche, ou premier passage)'})
        return jsonify(data)

    @bp.route('/chains')
    def get_chains():
        """Retourne les chaines causales validees."""
        limit = request.args.get('limit', 20, type=int)
        pattern_type = request.args.get('type')
        try:
            conn = ctx.db_manager.get_connection()
            if pattern_type:
                rows = conn.execute(
                    "SELECT chain_id, pattern_type, confidence, horizon_days, "
                    "conditions_summary, outcome_summary, created_at, engine_version "
                    "FROM validated_chains WHERE pattern_type = %s "
                    "ORDER BY created_at DESC LIMIT %s",
                    (pattern_type, limit)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT chain_id, pattern_type, confidence, horizon_days, "
                    "conditions_summary, outcome_summary, created_at, engine_version "
                    "FROM validated_chains ORDER BY created_at DESC LIMIT %s",
                    (limit,)
                ).fetchall()
            chains = []
            for r in rows:
                chains.append({
                    'chain_id': r[0], 'pattern_type': r[1],
                    'confidence': r[2], 'horizon_days': r[3],
                    'conditions': r[4], 'outcome': r[5],
                    'created_at': str(r[6]),
                    **_version(r[7]),
                })
            return jsonify({'chains': chains, 'count': len(chains)})
        except Exception as e:
            logger.error("[PATTERN_ENGINE] /chains error: %s", e)
            return jsonify({'error': str(e)}), 500

    @bp.route('/templates')
    def get_templates():
        """Retourne les templates de patterns."""
        try:
            conn = ctx.db_manager.get_connection()
            rows = conn.execute(
                "SELECT template_id, pattern_type, chain_count, avg_confidence, "
                "hit_rate, condition_ranges, avg_outcome, updated_at, engine_version, coverage "
                "FROM pattern_templates ORDER BY engine_version DESC, chain_count DESC"
            ).fetchall()
            templates = []
            for r in rows:
                templates.append({
                    'template_id': r[0], 'pattern_type': r[1],
                    'chain_count': r[2], 'avg_confidence': r[3],
                    'hit_rate': r[4],
                    'condition_ranges': r[5] if isinstance(r[5], dict) else json.loads(r[5] or '{}'),
                    'avg_outcome': r[6] if isinstance(r[6], dict) else json.loads(r[6] or '{}'),
                    'updated_at': str(r[7]),
                    'coverage': r[9],
                    **_version(r[8]),
                })
            return jsonify({'templates': templates, 'count': len(templates)})
        except Exception as e:
            logger.error("[PATTERN_ENGINE] /templates error: %s", e)
            return jsonify({'error': str(e)}), 500

    @bp.route('/stats')
    def get_stats():
        """Statistiques globales du Pattern Engine."""
        cached = redis_get('pattern:stats')
        if cached and cached.get('engine_version') == ENGINE_VERSION:
            return jsonify(cached)
        try:
            from .concordance import update_stats
            stats = update_stats(ctx.db_manager)
            if not stats:
                return jsonify({'error': 'statistiques indisponibles'}), 500
            conn = ctx.db_manager.get_connection()

            types_rows = conn.execute(
                "SELECT pattern_type, COUNT(*), AVG(confidence) "
                "FROM validated_chains WHERE engine_version = %s GROUP BY pattern_type", (ENGINE_VERSION,)
            ).fetchall()
            by_type = {r[0]: {'count': r[1], 'avg_confidence': round(r[2], 3) if r[2] is not None else None}
                       for r in types_rows}

            return jsonify({**stats, 'chains_by_type': by_type})
        except Exception as e:
            logger.error("[PATTERN_ENGINE] /stats error: %s", e)
            return jsonify({'error': str(e)}), 500

    @bp.route('/snapshots')
    def get_snapshots():
        """Retourne les derniers snapshots."""
        limit = request.args.get('limit', 10, type=int)
        try:
            conn = ctx.db_manager.get_connection()
            rows = conn.execute(
                "SELECT snapshot_id, trigger_type, omega_risk_level, bed_score, "
                "vix_value, spy_change_pct, resolution_status, created_at, engine_version, coverage "
                "FROM causal_snapshots ORDER BY created_at DESC LIMIT %s",
                (limit,)
            ).fetchall()
            snapshots = []
            for r in rows:
                snapshots.append({
                    'snapshot_id': r[0], 'trigger_type': r[1],
                    'omega_risk_level': r[2], 'bed_score': r[3],
                    'vix_value': r[4], 'spy_change_pct': r[5],
                    'status': r[6], 'created_at': str(r[7]),
                    'coverage': r[9],
                    **_version(r[8]),
                })
            return jsonify({'snapshots': snapshots, 'count': len(snapshots)})
        except Exception as e:
            logger.error("[PATTERN_ENGINE] /snapshots error: %s", e)
            return jsonify({'error': str(e)}), 500

    return bp
