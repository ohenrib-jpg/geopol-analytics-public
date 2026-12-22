"""
Flask/modules/weak_signals/routes.py
API en lecture des signaux faibles (publique : données publiques et mesures dérivées, comme /relations/api/*).

  GET /signals/api/status    état du dernier passage : enregistreurs, séries, niveaux (Redis ; « warming » s'il n'y a rien encore)
  GET /signals/api/signals   écarts notables du dernier passage, avec la description de leur mesure
  GET /signals/api/metrics   registre des mesures (panneau, unité, méthode, limites)
  GET /signals/api/series    série d'un sujet avec sa référence ; ?format=csv pour l'export
  GET /signals/api/dated-events   événements datés « Relations et décisions » (ONU, bascules, avis) lus dans relation_events
"""

import logging
import math
from datetime import date, timedelta

from flask import Blueprint, Response, current_app, jsonify, request

from Flask.modules.weak_signals import registry, runner, view

logger = logging.getLogger(__name__)

MAX_DAYS = 730
MAX_DATED_DAYS = 365
DATED_ROW_CAP = 2000
LEVEL_ORDER = {'extreme': 0, 'active': 1, 'watch': 2}


def _read(key):
    from Flask.utils.redis_cache import redis_get
    return redis_get(key)


def _store():
    store = current_app.config.get('SIGNALS_STORE')
    if store is None:
        from Flask.modules.weak_signals.store import PgSignalStore
        store = PgSignalStore()
        current_app.config['SIGNALS_STORE'] = store
    return store


def _relations_store():
    """Le même stockage que l'API `/relations/api/*` : une seule source de vérité pour les événements."""
    store = current_app.config.get('RELATIONS_STORE')
    if store is None:
        from Flask.modules.relations.store import PgStore
        store = PgStore()
        current_app.config['RELATIONS_STORE'] = store
    return store


def _safe(value):
    """NaN et infinis ne passent pas en JSON : None à la place."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(v) for v in value]
    return value


def metric_info(metric: registry.Metric) -> dict:
    return {'id': metric.id, 'i18n_key': metric.i18n_key, 'panel': metric.panel, 'family': metric.family, 'lineage': list(metric.lineage), 'derived': metric.derived,
            'unit': metric.unit, 'unit_key': metric.unit_key, 'label': metric.label, 'method': metric.method, 'limits': list(metric.limits),
            'limits_fr': {code: registry.LIMITS_FR[code] for code in metric.limits}, 'transform': metric.transform,
            'window_days': metric.window_days, 'min_n': metric.min_n, 'floor_abs': metric.floor_abs, 'floor_rel': metric.floor_rel,
            'min_level': metric.min_level}


def create_signals_blueprint():
    bp = Blueprint('signals', __name__, url_prefix='/signals')

    @bp.route('/api/status')
    def api_status():
        try:
            status = _read(runner.KEY_STATUS)
            return jsonify(_safe({'success': True, 'warming': status is None, 'status': status}))
        except Exception as exc:
            logger.error('[SIGNAUX] /api/status : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500

    @bp.route('/api/signals')
    def api_signals():
        try:
            data = _read(runner.KEY_SIGNALS)
            if data is None:
                return jsonify({'success': True, 'warming': True, 'generated_at': None, 'events': []})
            events = []
            for event in data.get('events', []):
                metric = registry.BY_ID.get(event.get('metric'))
                if metric is None:
                    continue
                events.append(dict(event, info=metric_info(metric)))
            events.sort(key=lambda e: (LEVEL_ORDER.get(e.get('level'), 9), -abs(e.get('z') or 0)))
            return jsonify(_safe({'success': True, 'warming': False, 'generated_at': data.get('generated_at'), 'events': events}))
        except Exception as exc:
            logger.error('[SIGNAUX] /api/signals : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500

    @bp.route('/api/metrics')
    def api_metrics():
        return jsonify({'success': True, 'metrics': [metric_info(m) for m in registry.METRICS],
                        'limits': registry.LIMITS_FR})

    @bp.route('/api/series')
    def api_series():
        metric = registry.BY_ID.get(request.args.get('metric', ''))
        subject = request.args.get('subject', '')
        if metric is None or not registry.valid_subject(subject):
            return jsonify({'success': False, 'error': 'mesure ou sujet inconnu'}), 400
        try:
            days = max(1, min(MAX_DAYS, int(request.args.get('days', 90))))
        except (TypeError, ValueError):
            days = 90
        fmt = request.args.get('format', 'json')
        if fmt not in ('json', 'csv'):
            return jsonify({'success': False, 'error': 'format inconnu'}), 400
        try:
            since = date.today() - timedelta(days=days + metric.window_days + 10)
            payload = view.series_payload(metric, subject, _store().series(metric.id, subject, since=since), days)
            if fmt == 'csv':
                return Response(view.to_csv(payload), mimetype='text/csv',
                                headers={'Content-Disposition': f'attachment; filename="{metric.id}_{subject.replace(":", "-")}.csv"'})
            return jsonify(_safe({'success': True, 'info': metric_info(metric), 'series': payload}))
        except Exception as exc:
            logger.error('[SIGNAUX] /api/series : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500

    @bp.route('/api/dated-events')
    def api_dated_events():
        try:
            days = max(1, min(MAX_DATED_DAYS, int(request.args.get('days', 60))))
        except (TypeError, ValueError):
            days = 60
        try:
            limit = max(1, min(view.DEFAULT_DATED_LIMIT * 2, int(request.args.get('limit', view.DEFAULT_DATED_LIMIT))))
        except (TypeError, ValueError):
            limit = view.DEFAULT_DATED_LIMIT
        try:
            since = date.today() - timedelta(days=days)
            store = _relations_store()
            rows = (store.query(sources=list(view.DATED_SOURCES), since=since, limit=DATED_ROW_CAP)
                    + store.query(kinds=list(view.DATED_KINDS), since=since, limit=DATED_ROW_CAP))
            events = view.dated_events_payload(rows, limit)
            return jsonify(_safe({'success': True, 'days': days, 'count': len(events), 'events': events}))
        except Exception as exc:
            logger.error('[SIGNAUX] /api/dated-events : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500

    return bp
