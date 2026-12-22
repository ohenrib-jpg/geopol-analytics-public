"""
Routes API FIRMS - NASA Fire Information for Resource Management System.

Blueprint /satellite/api/firms :
- GET /satellite/api/firms/active?bbox=W,S,E,N&days=1   détections brutes d'une zone, des days × 24 dernières heures
                                                       (NOAA-20 et NOAA-21 par défaut ; usage ponctuel : ~12 Mo pour le monde)
- GET /satellite/api/firms/grid                         grille mondiale agrégée (0,5°) — la couche de /map, 2D et 3D
- GET /satellite/api/firms/health

Une réponse sans données dit pourquoi (audit satellite du 07/12/2026, 0.1 et 0.3) : `success: False`, la raison, et pour
la grille `metadata.status` (`warming`, `error` + `reason`). Plus de « succès » vide : une source muette, une clé absente
ou une tâche en échec se lisaient comme « aucun feu ».
"""

import logging
import math

from flask import Blueprint, jsonify, request

from .services.firms_service import SOURCES, parse_sources

logger = logging.getLogger(__name__)

GRID_KEY = 'map:firms:grid'          # écrit par la tâche Celery fetch_firms_snapshot (toutes les 30 min, TTL 2 h)
GRID_QUEUE_LOCK = 'map:firms:queued'
STATUS_KEY = 'map:firms:status'        # trace du dernier échec de la tâche (30 min) : error + raison au lieu d'un « warming » éternel


def _empty_collection():
    return {'type': 'FeatureCollection', 'features': []}


def _bbox(raw: str):
    """« W,S,E,N » → chaîne normalisée, ou None si invalide. Les bornes d'une carte Leaflet dépassent ±180° aux petits
    zooms : elles sont ramenées au monde (−180 à 180, −90 à 90) ; restent invalides ce qui n'est pas 4 nombres finis et
    une emprise vide (W ≥ E ou S ≥ N après bornage)."""
    parts = raw.split(',')
    if len(parts) != 4:
        return None
    try:
        w, s, e, n = (float(p) for p in parts)
    except ValueError:
        return None
    if not all(math.isfinite(v) for v in (w, s, e, n)):
        return None
    w, e = max(-180.0, min(180.0, w)), max(-180.0, min(180.0, e))
    s, n = max(-90.0, min(90.0, s)), max(-90.0, min(90.0, n))
    if w >= e or s >= n:
        return None
    return ','.join(f'{v:.4f}'.rstrip('0').rstrip('.') for v in (w, s, e, n))


def create_firms_blueprint(firms_service):
    """Cree le blueprint pour les routes FIRMS.

    Args:
        firms_service: Instance de FIRMSService
    """
    bp = Blueprint('satellite_firms', __name__, url_prefix='/satellite/api/firms')

    @bp.route('/active')
    def active_fires():
        """Feux actifs d'une zone (GeoJSON), détections des `days` × 24 dernières heures.

        Query params:
            bbox: W,S,E,N (requis)
            days: 1-10 (défaut 1), fenêtre glissante de days × 24 h
            source: sources FIRMS séparées par des virgules (défaut : VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT)
        """
        try:
            raw_bbox = request.args.get('bbox', '')
            if not raw_bbox:
                return jsonify({'success': False, 'error': 'Parametre bbox requis (format: W,S,E,N)'}), 400
            bbox = _bbox(raw_bbox)
            if bbox is None:
                return jsonify({'success': False, 'error': 'bbox doit avoir 4 nombres W,S,E,N avec W < E et S < N'}), 400
            source = request.args.get('source') or None
            _, refused = parse_sources(source)
            if refused:
                return jsonify({'success': False,
                                'error': f"source FIRMS inconnue : {', '.join(refused)[:80]} (servies : {', '.join(SOURCES)})"}), 400
            days = request.args.get('days', 1, type=int)

            result = firms_service.get_active_fires(bbox, days, source)
            features = result.get('features') or []
            body = {
                'success': bool(result.get('success')),
                'data': {'type': 'FeatureCollection', 'features': features},
                'mode': firms_service.mode,
                'count': len(features),
                'metadata': result.get('metadata') or {},
            }
            if not body['success']:
                body['error'] = result.get('error') or 'échec FIRMS sans raison donnée'
                return jsonify(body), (503 if not firms_service.api_available else 502)
            return jsonify(body)

        except Exception as e:
            logger.error(f"[FIRMS] Erreur /active: {e.__class__.__name__}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/grid')
    def fire_grid():
        """Feux actifs agrégés en cellules de 0,5° (audit /map A4) : Redis d'abord (tâche Celery), jamais d'appel FIRMS ici.

        Même forme que /active ({success, data: FeatureCollection, mode, count}) : les lecteurs existants fonctionnent ;
        chaque cellule porte count, frp_total, frp_max (MW), high_confidence, acq_date, acq_time.
        Sans grille, `success: False` et `metadata.status` : 'warming' (cache froid : la tâche est déclenchée UNE fois,
        verrou 120 s) ou 'error' avec sa raison (clé absente, sources muettes ou en échec, exception de la tâche).
        Une grille servie alors que le dernier calcul a échoué le dit (`metadata.refresh_error`).
        """
        try:
            from Flask.utils.redis_cache import redis_get, redis_conn
            grid = redis_get(GRID_KEY)
            failure = redis_get(STATUS_KEY)
            failed = isinstance(failure, dict) and failure.get('status') == 'error'
            if grid and grid.get('features') is not None:
                meta = dict(grid.get('metadata') or {})
                if failed:
                    meta['refresh_error'] = {k: failure.get(k) for k in ('reason', 'detail', 'at') if failure.get(k)}
                return jsonify({'success': True, 'data': grid, 'mode': firms_service.mode,
                                'count': len(grid.get('features', [])), 'metadata': meta})

            if not firms_service.api_available:
                return jsonify({'success': False, 'error': 'clé NASA FIRMS absente du serveur', 'data': _empty_collection(),
                                'mode': firms_service.mode, 'count': 0,
                                'metadata': {'status': 'error', 'reason': 'no_map_key'}})

            try:
                r = redis_conn()
                if r and r.set(GRID_QUEUE_LOCK, '1', nx=True, ex=120):
                    from Flask.tasks.scheduled_tasks import fetch_firms_snapshot
                    fetch_firms_snapshot.apply_async(queue='data')
                    logger.info("[FIRMS] Cache froid de la grille — tâche Celery déclenchée (verrou 120 s)")
            except Exception as e:
                logger.warning(f"[FIRMS] Impossible de déclencher la tâche de la grille: {e}")
            # Dernier passage de la tâche en échec : le dire (clé absente du processus Celery, sources muettes…) plutôt que
            # laisser croire à un calcul en cours ; la tâche reste mise en file pour qu'une réparation se voie seule.
            if failed:
                meta = {'status': 'error', 'reason': failure.get('reason') or 'unknown', 'at': failure.get('at')}
                if failure.get('detail'):
                    meta['detail'] = failure['detail']
                error = 'grille des feux en échec'
            else:
                meta = {'status': 'warming'}
                error = 'grille des feux en cours de calcul'
            return jsonify({'success': False, 'error': error, 'data': _empty_collection(), 'mode': firms_service.mode,
                            'count': 0, 'metadata': meta})
        except Exception as e:
            logger.error(f"[FIRMS] Erreur /grid: {e.__class__.__name__}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/health')
    def health():
        """Health check du service FIRMS."""
        try:
            health_data = firms_service.get_health()
            return jsonify({
                'success': True,
                **health_data
            })
        except Exception as e:
            logger.error(f"[FIRMS] Erreur /health: {e.__class__.__name__}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    return bp
