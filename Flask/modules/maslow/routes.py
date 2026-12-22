"""
Flask/modules/maslow/routes.py
API cache-only pour Maslow Souverain.
Toutes les routes lisent depuis Redis (pre-calcule par Celery Beat).
"""

import logging
import math
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
from Flask.utils.redis_cache import redis_get, redis_conn

logger = logging.getLogger(__name__)


def _sanitize_nan(obj):
    """Remplace récursivement float NaN/Inf par None pour JSON valide."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: _sanitize_nan(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_nan(v) for v in obj]
    return obj

VALID_COUNTRIES = {'FR', 'US', 'JP', 'DE', 'CN'}


def _trigger_warming(country: str):
    """Lance compute_pyramid si pas de cache et pas de warming en cours."""
    if country not in VALID_COUNTRIES:
        return
    rc = redis_conn()
    if not rc:
        return
    lock_key = f'maslow:{country.lower()}:warming_lock'
    if rc.set(lock_key, '1', nx=True, ex=300):
        try:
            from Flask.celery_app import celery_app
            celery_app.send_task('geopol.maslow.compute_pyramid',
                                args=(country,),
                                queue='data')
            logger.info(f'[MASLOW] Warming triggered for {country}')
        except Exception as e:
            logger.warning(f'[MASLOW] Warming trigger failed: {e}')
            rc.delete(lock_key)


def create_maslow_blueprint(ctx: AppContext) -> Blueprint:
    bp = Blueprint('maslow', __name__, url_prefix='/maslow/api')

    def _get_country():
        return request.args.get('country', 'FR').upper()

    # ── Pyramide complete ──────────────────────────────────────────────────
    @bp.route('/pyramid')
    def pyramid():
        country = _get_country()
        data = redis_get(f'maslow:{country.lower()}:pyramid')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        _trigger_warming(country)
        return jsonify({
            'success': False,
            'error': f'Pyramide Maslow {country} pas encore en cache',
            'warming': True,
        }), 503

    # ── Detail d'un niveau ─────────────────────────────────────────────────
    @bp.route('/level/<int:level>')
    def level_detail(level):
        if level < 1 or level > 5:
            return jsonify({'success': False, 'error': 'Level must be 1-5'}), 400
        country = _get_country()
        data = redis_get(f'maslow:{country.lower()}:level_{level}')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, 'level': level, **data}))
        return jsonify({
            'success': False,
            'error': f'Niveau {level} pas encore en cache',
            'warming': True,
        }), 503

    # ── Effet ciseau (gap + velocite + tension) ────────────────────────────
    @bp.route('/gap')
    def scissor_gap():
        country = _get_country()
        data = redis_get(f'maslow:{country.lower()}:pyramid')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({
                'success': True,
                'country': country,
                'gap': data.get('gap'),
                'gap_velocity': data.get('gap_velocity'),
                'tension': data.get('tension'),
                'timestamp': data.get('timestamp'),
            }))
        return jsonify({'success': False, 'error': 'Donnees ciseau indisponibles', 'warming': True}), 503

    # ── Historique (52 semaines) ───────────────────────────────────────────
    @bp.route('/history')
    def history():
        country = _get_country()
        weeks = request.args.get('weeks', 52, type=int)
        data = redis_get(f'maslow:{country.lower()}:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({
                'success': True,
                'country': country,
                'weeks': min(weeks, len(data)),
                'data': data[:weeks],
            }))
        return jsonify({'success': False, 'error': 'Historique indisponible', 'warming': True}), 503

    # ── Prediction cascade ─────────────────────────────────────────────────
    @bp.route('/cascade')
    def cascade():
        country = _get_country()
        data = redis_get(f'maslow:{country.lower()}:pyramid')
        if data and isinstance(data, dict):
            cascade_info = data.get('cascade_risk', {})
            return jsonify(_sanitize_nan({'success': True, 'country': country, **cascade_info}))
        return jsonify({'success': False, 'error': 'Prediction cascade indisponible', 'warming': True}), 503

    return bp
