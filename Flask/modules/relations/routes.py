"""
Flask/modules/relations/routes.py
API en lecture des relations entre États (publique, comme `/investo-meter/api/weak-signals` : données publiques).

  GET /relations/api/events   acte par acte, filtrable (acteur, cible, famille, nature, sens, période, intensité)
  GET /relations/api/pairs    comptage par couple acteur -> cible sur une période
  GET /relations/api/daily    relations bilatérales GDELT : série journalière d'un couple (ton, Goldstein, coopération)
  GET /relations/api/summary  synthèse par pays (pression subie et exercée, bascules) et candidats du détecteur
  GET /relations/api/status   état de chaque source au dernier relevé + volumes en base + état de GDELT et de l'ONU
"""

import logging
import re
from datetime import date, timedelta

from flask import Blueprint, current_app, jsonify, request

from Flask.modules.relations.model import KINDS, LAYERS, STANCES

logger = logging.getLogger(__name__)

MAX_LIMIT = 500
MAX_DAYS = 3650
_CODE = re.compile(r'^(\*|[A-Z]{2})$')


def _store():
    store = current_app.config.get('RELATIONS_STORE')
    if store is None:
        from Flask.modules.relations.store import PgStore
        store = PgStore()
        current_app.config['RELATIONS_STORE'] = store
    return store


def _daily_store():
    store = current_app.config.get('RELATIONS_DAILY_STORE')
    if store is None:
        from Flask.modules.relations.daily_store import PgDailyStore
        store = PgDailyStore()
        current_app.config['RELATIONS_DAILY_STORE'] = store
    return store


def _int(name, default, low, high):
    try:
        return max(low, min(high, int(request.args.get(name, default))))
    except (TypeError, ValueError):
        return default


def _csv(name, allowed):
    values = [v for v in (request.args.get(name) or '').split(',') if v]
    return [v for v in values if v in allowed] or None


def _code(name):
    value = (request.args.get(name) or '').strip().upper()
    return value if _CODE.match(value) else None


def create_relations_blueprint():
    bp = Blueprint('relations', __name__, url_prefix='/relations')

    @bp.route('/api/events')
    def api_events():
        try:
            since = date.today() - timedelta(days=_int('days', 90, 1, MAX_DAYS))
            rows = _store().query(
                actor=_code('actor'), target=_code('target'), layers=_csv('layers', LAYERS), kinds=_csv('kinds', KINDS),
                stances=_csv('stances', STANCES), since=since, min_severity=_int('min_severity', 1, 1, 4),
                limit=_int('limit', 200, 1, MAX_LIMIT))
            return jsonify({'success': True, 'count': len(rows), 'events': rows})
        except Exception as exc:
            logger.error('[RELATIONS] /api/events : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500

    @bp.route('/api/pairs')
    def api_pairs():
        try:
            since = date.today() - timedelta(days=_int('days', 90, 1, MAX_DAYS))
            rows = _store().pairs(since=since, min_severity=_int('min_severity', 1, 1, 4),
                                  limit=_int('limit', 500, 1, 2000))
            return jsonify({'success': True, 'count': len(rows), 'pairs': rows})
        except Exception as exc:
            logger.error('[RELATIONS] /api/pairs : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500

    @bp.route('/api/daily')
    def api_daily():
        """Série journalière d'un couple dirigé (`actor` et `target` obligatoires, codes ISO alpha-2). Un jour mal couvert
        par les fichiers GDELT est rendu avec `valid: false` : ce n'est pas un jour calme."""
        actor, target = _code('actor'), _code('target')
        if not actor or not target or '*' in (actor, target):
            return jsonify({'success': False, 'error': 'actor et target (ISO alpha-2) sont requis'}), 400
        try:
            from Flask.modules.relations.gdelt_runner import is_valid_day
            since = date.today() - timedelta(days=_int('days', 30, 1, 120))
            coverage = {c['day']: c for c in _daily_store().coverage(since)}
            rows = {r['day']: r for r in _daily_store().window(since, actor=actor, target=target)}
            series = []
            for day in sorted(coverage):
                c, r = coverage[day], rows.get(day)
                n = r['n_events'] if r else 0
                series.append({
                    'day': day, 'valid': is_valid_day(c),
                    'coverage': round(c['slots_ok'] / c['slots_expected'], 2) if c['slots_expected'] else 0.0,
                    'events': n, 'mentions': r['n_mentions'] if r else 0,
                    'tone': round(r['tone_sum'] / n, 2) if n else None,
                    'goldstein': round(r['gold_sum'] / n, 2) if n else None,
                    'cooperation_share': round((r['q1'] + r['q2']) / n, 2) if n else None,
                    'quad': [r['q1'], r['q2'], r['q3'], r['q4']] if r else [0, 0, 0, 0],
                    'codes': r['codes'] if r else {}})
            return jsonify({'success': True, 'actor': actor, 'target': target, 'count': len(series), 'days': series})
        except Exception as exc:
            logger.error('[RELATIONS] /api/daily : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500

    @bp.route('/api/summary')
    def api_summary():
        """Ce que lit le Trade-Bot (`relations:summary:latest`) et les écarts GDELT du dernier passage du détecteur
        (`relations:candidates:latest`) ; chacun porte sa date de calcul : une donnée ancienne se voit comme telle."""
        try:
            from Flask.utils.redis_cache import redis_get
            summary = redis_get('relations:summary:latest')
            candidates = redis_get('relations:candidates:latest')
        except Exception as exc:
            logger.error('[RELATIONS] /api/summary : %s', exc)
            return jsonify({'success': False, 'error': 'service indisponible'}), 500
        return jsonify({'success': True, 'summary': summary, 'candidates': candidates})

    @bp.route('/api/status')
    def api_status():
        try:
            from Flask.utils.redis_cache import redis_get
            status = redis_get('relations:status') or {}
            gdelt = redis_get('relations:gdelt:status') or {}
            un = redis_get('relations:un:status') or {}
        except Exception:
            status, gdelt, un = {}, {}, {}
        try:
            counts = _store().source_counts()
        except Exception as exc:
            logger.error('[RELATIONS] /api/status : %s', exc)
            counts = {}
        return jsonify({'success': True, 'last_run': status.get('generated_at'),
                        'sources': status.get('sources', {}), 'stored': counts, 'gdelt': gdelt, 'un': un})

    return bp
