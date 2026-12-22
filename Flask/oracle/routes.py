"""
Oracle Prospective — Routes API
GET  /oracle/latest    → Dernière prévision (Redis cache → DB fallback)
GET  /oracle/history   → Historique 30 jours
POST /oracle/refresh   → Déclenche pipeline Celery manuellement
"""

from flask import Blueprint, jsonify, request, render_template
import json
import logging
from Flask.utils.access import login_quota

logger = logging.getLogger(__name__)

oracle_bp = Blueprint('oracle', __name__, url_prefix='/oracle')


@oracle_bp.route('/dashboard')
def oracle_dashboard():
    """Dashboard Oracle — 6 panneaux : trajectoire, domaines, epistemique, GT, provenance, validation."""
    return render_template('oracle_dashboard.html')


def _get_redis():
    try:
        import redis
        return redis.Redis(host='localhost', port=6379, socket_timeout=2)
    except Exception:
        return None


@oracle_bp.route('/latest')
def oracle_latest():
    """Dernière prévision Oracle — Redis d'abord, puis DB."""
    # 1) Redis cache — oracle:adjusted (Phase II) en priorite, fallback oracle:latest
    r = _get_redis()
    if r:
        try:
            cached = r.get('oracle:adjusted') or r.get('oracle:latest')
            if cached:
                data = json.loads(cached)
                data['_source'] = 'redis'
                return jsonify({'success': True, **data}), 200
        except Exception as e:
            logger.warning(f"[ORACLE] Redis read error: {e}")

    # 2) Fallback DB
    try:
        from Flask.oracle.oracle_db import get_recent_forecasts
        rows = get_recent_forecasts(limit=1)
        if rows:
            forecast = rows[0]
            forecast['_source'] = 'db'
            # Normaliser structure DB → format attendu par le frontend
            # scenarios: {optimiste, neutre, pessimiste}
            if 'scenarios' not in forecast:
                forecast['scenarios'] = {}
                for stype in ('optimiste', 'neutre', 'pessimiste'):
                    key = f'scenario_{stype}'
                    if key in forecast and forecast[key]:
                        forecast['scenarios'][stype] = forecast[key]
            # domain_scores: reconstruit depuis les scénarios si absent
            if 'domain_scores' not in forecast:
                forecast['domain_scores'] = {}
            return jsonify({'success': True, **forecast}), 200
    except Exception as e:
        logger.warning(f"[ORACLE] DB fallback error: {e}")

    return jsonify({
        'success': True,
        'empty': True,
        'message': 'Aucune prévision disponible — pipeline en attente'
    }), 200


@oracle_bp.route('/history')
def oracle_history():
    """Historique des prévisions."""
    limit = min(int(request.args.get('limit', 50)), 200)
    try:
        from Flask.oracle.oracle_db import get_recent_forecasts
        forecasts = get_recent_forecasts(limit=limit)
        return jsonify({
            'success': True,
            'data': forecasts,
            'count': len(forecasts)
        }), 200
    except Exception as e:
        logger.error(f"[ORACLE] History error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@oracle_bp.route('/refresh', methods=['POST'])
@login_quota('job')
def oracle_refresh():
    """Déclenche le pipeline Oracle via Celery."""
    try:
        from Flask.tasks.oracle_tasks import run_oracle_pipeline
        task = run_oracle_pipeline.delay()
        logger.info(f"[ORACLE] Pipeline déclenché → Celery task {task.id}")
        return jsonify({
            'success': True,
            'message': 'Pipeline Oracle lancé en arrière-plan',
            'task_id': task.id
        }), 202
    except Exception as e:
        logger.error(f"[ORACLE] Refresh error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@oracle_bp.route('/outcomes')
def oracle_outcomes():
    """Résultats de validation P4 — précision des prévisions passées."""
    limit = min(int(request.args.get('limit', 30)), 100)
    try:
        from Flask.oracle.oracle_db import get_recent_outcomes, get_validation_stats
        outcomes = get_recent_outcomes(limit=limit)
        stats = get_validation_stats()
        return jsonify({
            'success': True,
            'data': outcomes,
            'stats': stats,
            'count': len(outcomes),
        }), 200
    except Exception as e:
        logger.error(f"[ORACLE] Outcomes error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@oracle_bp.route('/weights')
def oracle_weights():
    """Poids dynamiques de fusion par domaine (calculés par P4)."""
    try:
        from Flask.oracle.components import METHOD
        from Flask.oracle.oracle_db import get_forecast_source_weights
        weights = get_forecast_source_weights()
        # Enrichir avec les stats Redis si disponible (calculées sous la méthode en cours ; sinon poids a priori)
        source = 'default'
        try:
            import redis
            r = redis.Redis(host='localhost', port=6379, socket_timeout=2,
                            decode_responses=True)
            cached = r.get('oracle:source_weights')
            extra = json.loads(cached) if cached else None
            if isinstance(extra, dict) and extra.get('method') == METHOD:
                source = 'redis'
                weights['sample_size'] = extra.get('sample_size', 0)
                weights['avg_precision'] = extra.get('avg_precision', {})
        except Exception:
            pass
        weights['_source'] = source
        return jsonify({'success': True, **weights}), 200
    except Exception as e:
        logger.error(f"[ORACLE] Weights error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@oracle_bp.route('/validate', methods=['POST'])
@login_quota('job')
def oracle_validate():
    """Déclenche manuellement la validation P4 via Celery."""
    try:
        from Flask.tasks.oracle_tasks import validate_oracle_forecasts
        task = validate_oracle_forecasts.delay()
        return jsonify({
            'success': True,
            'message': 'Validation P4 lancée en arrière-plan',
            'task_id': task.id
        }), 202
    except Exception as e:
        logger.error(f"[ORACLE] Validate trigger error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


def _mark_sovereignty(events):
    """Repère de souveraineté du lieu de chaque événement (`sovereignty`, None sans problème de souveraineté ; règle 4
    de l'auteur du 29/11/2026, addendum 122). Un échec de lecture laisse le champ absent (None), jamais un repère
    deviné."""
    try:
        from Flask.lib.omega_zones import sovereignty_of
    except Exception as e:
        logger.warning(f"[ORACLE] Repères de souveraineté indisponibles : {e}")
        return
    for ev in events:
        if isinstance(ev, dict):
            try:
                ev['sovereignty'] = sovereignty_of(ev.get('location'))
            except Exception as e:
                logger.warning(f"[ORACLE] Repère de souveraineté de {ev.get('location')!r} : {e}")
                ev['sovereignty'] = None


@oracle_bp.route('/events')
def oracle_events():
    """Events géopolitiques actifs détectés par l'EVENT DETECTOR."""
    limit = min(int(request.args.get('limit', 20)), 50)
    try:
        from Flask.oracle.oracle_db import get_active_events, get_events_summary
        events  = get_active_events(limit=limit)
        summary = get_events_summary()
        _mark_sovereignty(events + list((summary or {}).get('top_events') or []))
        return jsonify({
            'success': True,
            'events':  events,
            'summary': summary,
            'count':   len(events),
        }), 200
    except Exception as e:
        logger.error(f"[ORACLE] Events error: {e}")
        return jsonify({'success': False, 'error': str(e), 'events': [], 'count': 0}), 200


@oracle_bp.route('/calibration')
def oracle_calibration_status():
    """P5 — État de la calibration statistique (LoRA-inspired)."""
    try:
        from Flask.oracle.lora_trainer import get_calibration_stats, _last_training_n
        from Flask.oracle.oracle_db import get_connection
        stats = get_calibration_stats()
        # Compter les outcomes disponibles pour savoir combien de nouveaux depuis dernier run
        try:
            conn = get_connection()
            n_total = conn.execute(
                "SELECT COUNT(*) FROM forecast_outcome WHERE reality_tension IS NOT NULL"
            ).fetchone()[0]
            conn.close()
        except Exception:
            n_total = 0
        stats['n_outcomes_total'] = n_total
        stats['n_new_since_last'] = n_total - _last_training_n()
        stats['threshold']        = 30
        stats['ready_for_training'] = n_total >= 30
        return jsonify({'success': True, **stats}), 200
    except Exception as e:
        logger.error('[ORACLE] Calibration status error: %s', e)
        return jsonify({'success': False, 'error': str(e)}), 500


@oracle_bp.route('/calibration/train', methods=['POST'])
@login_quota('job')
def oracle_calibration_train():
    """P5 — Déclenche manuellement la calibration statistique via Celery."""
    force = request.args.get('force', 'false').lower() == 'true'
    try:
        from Flask.tasks.lora_tasks import trigger_lora_calibrate
        result = trigger_lora_calibrate(force=force)
        return jsonify(result), 202 if result.get('success') else 500
    except Exception as e:
        logger.error('[ORACLE] Calibration train trigger error: %s', e)
        return jsonify({'success': False, 'error': str(e)}), 500


@oracle_bp.route('/epistemic')
def oracle_epistemic():
    """
    Enveloppe epistemique complete — plage de lecture DS + correction GT.
    Retourne : bel/pl, ignorance, betP, plage_de_lecture, gt_correction.
    """
    r = _get_redis()
    if r:
        try:
            cached = r.get('oracle:adjusted') or r.get('oracle:latest')
            if cached:
                data = json.loads(cached)
                envelope = data.get('epistemic')
                if envelope:
                    return jsonify({
                        'success': True,
                        'tension_score': data.get('tension_score'),
                        'confidence': data.get('confidence'),
                        **envelope,
                    }), 200
        except Exception as e:
            logger.warning("[ORACLE] Epistemic redis error: %s", e)

    return jsonify({
        'success': False,
        'message': 'Enveloppe epistemique non disponible — pipeline en attente'
    }), 200


@oracle_bp.route('/game-theory/overlay')
def oracle_game_theory_overlay():
    """Summaries des 4 scenarios GT pour overlay dashboard Oracle."""
    r = _get_redis()
    scenarios = {}
    if r:
        for sid in ('ormuz', 'red_sea', 'taiwan', 'kashmir'):
            try:
                raw = r.get(f'game_theory:{sid}:latest')
                if raw:
                    s = json.loads(raw)
                    scenarios[sid] = {
                        'label': s.get('label', sid),
                        'overall_risk': s.get('overall_risk', 'unknown'),
                        'game_value': s.get('game_value'),
                        'ds_confidence': s.get('ds_confidence'),
                        'ds_ignorance': s.get('ds_ignorance'),
                        'escalation_belief': s.get('escalation_belief'),
                        'escalation_plausibility': s.get('escalation_plausibility'),
                        'delta_signals': s.get('delta_signals', {}),
                    }
            except Exception:
                continue

    # Aggregate metrics
    agg = {}
    try:
        raw_agg = r.get('game_theory:aggregate:metrics') if r else None
        if raw_agg:
            agg = json.loads(raw_agg)
    except Exception:
        pass

    return jsonify({
        'success': True,
        'scenarios': scenarios,
        'aggregate': agg,
        'count': len(scenarios),
    }), 200


@oracle_bp.route('/lora-export')
def oracle_lora_export():
    """Exporte les paires LoRA pour fine-tuning P5."""
    min_prec = float(request.args.get('min_precision', 0.3))
    try:
        from Flask.oracle.oracle_db import export_lora_pairs
        pairs = export_lora_pairs(min_precision=min_prec)
        return jsonify({
            'success': True,
            'pairs': pairs,
            'count': len(pairs),
            'min_precision': min_prec,
        }), 200
    except Exception as e:
        logger.error(f"[ORACLE] LoRA export error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500
