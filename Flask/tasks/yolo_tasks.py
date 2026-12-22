"""
Tâches Celery pour la détection YOLO satellite et le renouvellement du token CDSE.
Déporte le chargement du modèle (yolov8s.pt ~25 MB RAM) et l'inférence
dans le worker Celery, libérant gunicorn de cette charge.

Quota Redis : 50 détections/jour (clé yolo:quota:d:YYYYMMDD).
Token CDSE  : sat:cdse:token (JSON, TTL auto)
"""

import json
import logging
import os
import time
from datetime import datetime, timezone

import requests as _req

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# ============================================================================
# TOKEN CDSE — renouvellement périodique partagé entre workers
# ============================================================================

_CDSE_AUTH_URL = (
    'https://identity.dataspace.copernicus.eu'
    '/auth/realms/CDSE/protocol/openid-connect/token'
)
_CDSE_REDIS_KEY = 'sat:cdse:token'
_CDSE_STATUS_KEY = 'sat:cdse:status'     # dernier renouvellement : succès ou raison (santé des sources, audit satellite 0.6)


def _get_redis():
    from Flask.utils.redis_cache import redis_conn
    return redis_conn()


def _trace_refresh(success: bool, error: str = None):
    """Trace du dernier renouvellement du jeton (24 h), sans le jeton ni les identifiants : la santé des sources du
    panneau dit un échec au lieu d'un jeton simplement absent."""
    status = {'success': success, 'at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    if error:
        status['error'] = error
    try:
        r = _get_redis()
        if r:
            r.set(_CDSE_STATUS_KEY, json.dumps(status), ex=86400)
    except Exception as e:
        logger.debug('[CDSE] Trace du renouvellement non écrite : %s', e.__class__.__name__)


@celery_app.task(name='Flask.tasks.yolo_tasks.refresh_cdse_token',
                 bind=True, time_limit=30, soft_time_limit=25)
def refresh_cdse_token(self):
    """
    Renouvelle le token OAuth2 CDSE Copernicus et le stocke dans Redis.
    Exécuté toutes les 50 min par Celery Beat (tokens expirent à 60 min).
    Clé Redis : sat:cdse:token  (JSON, TTL = expires_in - 60 s)
    """
    client_id     = os.environ.get('COPERNICUS_CLIENT_ID', '')
    client_secret = os.environ.get('COPERNICUS_CLIENT_SECRET', '')

    if not client_id or not client_secret:
        logger.warning('[CDSE] Credentials manquants — token non renouvelé')
        _trace_refresh(False, 'credentials_missing')
        return {'success': False, 'error': 'credentials_missing'}

    try:
        resp = _req.post(
            _CDSE_AUTH_URL,
            data={
                'grant_type':    'client_credentials',
                'client_id':     client_id,
                'client_secret': client_secret,
            },
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            timeout=15,
        )
        resp.raise_for_status()
        td = resp.json()
        token      = td['access_token']
        expires_in = max(60, td.get('expires_in', 300) - 60)  # marge 60 s

        payload = json.dumps({
            'token':       token,
            'expires_at':  time.time() + expires_in,
            'obtained_at': time.time(),
        })

        r = _get_redis()
        r.set(_CDSE_REDIS_KEY, payload, ex=int(expires_in))
        _trace_refresh(True)
        logger.info('[CDSE] Token renouvelé via Celery — TTL %ds', expires_in)
        return {'success': True, 'expires_in': expires_in}

    except Exception as e:
        logger.error('[CDSE] Échec renouvellement token: %s', e)
        code = getattr(getattr(e, 'response', None), 'status_code', None)
        _trace_refresh(False, e.__class__.__name__ + (f' {code}' if code else ''))
        return {'success': False, 'error': str(e)}


# ============================================================================
# QUOTA REDIS — 50 détections YOLO / jour
# ============================================================================

_YOLO_DAILY_LIMIT = 50


def _yolo_quota_check():
    """
    Vérifie et incrémente le quota YOLO journalier via Redis.
    Retourne (allowed, remaining, used_today).
    Fallback : autorise si Redis indisponible.
    """
    try:
        from Flask.utils.redis_cache import redis_conn
        r = redis_conn()
        if not r:
            return True, _YOLO_DAILY_LIMIT, 0

        now = datetime.now(timezone.utc)
        day_key = f"yolo:quota:d:{now.strftime('%Y%m%d')}"

        used = int(r.get(day_key) or 0)

        if used >= _YOLO_DAILY_LIMIT:
            return False, 0, used

        pipe = r.pipeline()
        pipe.incr(day_key)
        pipe.expire(day_key, 86400)
        results = pipe.execute()

        new_used = results[0]
        remaining = max(0, _YOLO_DAILY_LIMIT - new_used)
        return True, remaining, new_used
    except Exception as e:
        logger.warning(f"[YOLO] Redis quota indisponible: {e} — requête autorisée")
        return True, _YOLO_DAILY_LIMIT, 0


def _yolo_quota_status():
    """Retourne le quota sans incrémenter."""
    try:
        from Flask.utils.redis_cache import redis_conn
        r = redis_conn()
        if not r:
            return {'used': 0, 'remaining': _YOLO_DAILY_LIMIT, 'limit': _YOLO_DAILY_LIMIT}
        now = datetime.now(timezone.utc)
        day_key = f"yolo:quota:d:{now.strftime('%Y%m%d')}"
        used = int(r.get(day_key) or 0)
        remaining = max(0, _YOLO_DAILY_LIMIT - used)
        return {'used': used, 'remaining': remaining, 'limit': _YOLO_DAILY_LIMIT}
    except Exception:
        return {'used': 0, 'remaining': _YOLO_DAILY_LIMIT, 'limit': _YOLO_DAILY_LIMIT}


# ============================================================================
# HELPER — contexte Flask
# ============================================================================

_cached_app = None


def _get_app():
    """Crée/récupère l'app Flask — cached par worker process."""
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    try:
        from flask import current_app
        return current_app._get_current_object()
    except RuntimeError:
        pass
    import os
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app


# ============================================================================
# TÂCHES CELERY
# ============================================================================

@celery_app.task(name='Flask.tasks.yolo_tasks.yolo_detect',
                 bind=True, time_limit=120, soft_time_limit=90)
def yolo_detect(self, layer_id, bbox_str, zoom, date=None):
    """
    Détection YOLO sur tuiles XYZ — exécutée dans le worker Celery.

    Args:
        layer_id: ID de la couche satellite
        bbox_str: "lng_min,lat_min,lng_max,lat_max"
        zoom: niveau de zoom (8-16)
        date: date YYYY-MM-DD optionnelle (couches GIBS)

    Returns:
        dict avec detections, statistics, temporal_comparison, count
    """
    start = time.time()
    logger.info(f"[YOLO] Tâche {self.request.id}: detect {layer_id} bbox={bbox_str} z={zoom}")

    try:
        app = _get_app()
        with app.app_context():
            layer_catalog = app.config.get('LAYER_CATALOG') or app.config.get('layer_catalog')

            from Flask.modules.satellite.services.yolo_service import YOLOSatelliteDetector
            detector = YOLOSatelliteDetector()
            result = detector.detect_in_bounds(layer_id, bbox_str, zoom, layer_catalog, date)

            elapsed = round(time.time() - start, 2)

            if isinstance(result, list):
                if result and isinstance(result[0], dict) and result[0].get('class') == 'zone_trop_large':
                    return {
                        'success': False,
                        'error': result[0].get('error', 'Zone trop large — zoomez davantage'),
                        'detections': [],
                        'elapsed': elapsed
                    }
                return {
                    'success': True,
                    'detections': result,
                    'count': len(result),
                    'statistics': {},
                    'temporal_comparison': {},
                    'elapsed': elapsed
                }
            elif isinstance(result, dict) and 'detections' in result:
                return {
                    'success': True,
                    'detections': result.get('detections', []),
                    'statistics': result.get('statistics', {}),
                    'temporal_comparison': result.get('temporal_comparison', {}),
                    'count': len(result.get('detections', [])),
                    'elapsed': elapsed
                }
            else:
                return {
                    'success': False,
                    'error': f'Format inattendu: {type(result)}',
                    'detections': [],
                    'elapsed': elapsed
                }

    except ImportError as e:
        err = str(e)
        logger.error(f"[YOLO] Import error: {err}")
        return {'success': False, 'error': f'Dépendances manquantes: {err}', 'detections': []}

    except FileNotFoundError as e:
        logger.warning(f"[YOLO] Modèle manquant: {e}")
        return {'success': False, 'error': 'Modèle YOLO non trouvé (yolov8s.pt)', 'detections': []}

    except Exception as e:
        logger.error(f"[YOLO] Erreur detect: {e}", exc_info=True)
        return {'success': False, 'error': str(e), 'detections': []}


@celery_app.task(name='Flask.tasks.yolo_tasks.yolo_detect_sentinel2',
                 bind=True, time_limit=180, soft_time_limit=150)
def yolo_detect_sentinel2(self, bbox_str, date=None, max_cloud=20):
    """
    Détection YOLO sur image Sentinel-2 réelle (Copernicus CDSE).

    Args:
        bbox_str: "lon_min,lat_min,lon_max,lat_max"
        date: date cible YYYY-MM-DD
        max_cloud: couverture nuageuse max %

    Returns:
        dict avec detections, statistics, sentinel2_metadata
    """
    start = time.time()
    logger.info(f"[YOLO_S2] Tâche {self.request.id}: sentinel2 bbox={bbox_str} date={date}")

    try:
        app = _get_app()
        with app.app_context():
            image_acquisition_service = app.config.get('IMAGE_ACQUISITION_SERVICE') or \
                                        app.config.get('image_acquisition_service')

            if image_acquisition_service is None:
                return {
                    'success': False,
                    'error': "Service d'acquisition d'images non initialisé"
                }

            from Flask.modules.satellite.services.yolo_service import YOLOSatelliteDetector
            detector = YOLOSatelliteDetector()
            result = detector.detect_sentinel2(
                bbox_str=bbox_str,
                date=date,
                max_cloud=max_cloud,
                image_acquisition=image_acquisition_service
            )

            elapsed = round(time.time() - start, 2)
            result['elapsed'] = elapsed
            result['success'] = True
            return result

    except ValueError as e:
        return {'success': False, 'error': str(e)}
    except Exception as e:
        logger.error(f"[YOLO_S2] Erreur: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.yolo_tasks.yolo_compare',
                 bind=True, time_limit=120, soft_time_limit=90)
def yolo_compare(self, layer_id, bbox_str, zoom, timestamp1, timestamp2):
    """
    Compare deux détections temporelles pour une zone.

    Args:
        layer_id: ID de la couche
        bbox_str: "lng_min,lat_min,lng_max,lat_max"
        zoom: niveau de zoom
        timestamp1, timestamp2: timestamps UNIX

    Returns:
        dict avec comparison
    """
    logger.info(f"[YOLO] Tâche {self.request.id}: compare {layer_id} t1={timestamp1} t2={timestamp2}")

    try:
        parts = [float(p.strip()) for p in bbox_str.split(',')]
        if len(parts) != 4:
            raise ValueError(f"bbox invalide: {bbox_str}")
        bbox = tuple(parts)
        zoom = max(8, min(16, int(zoom)))
        timestamp1 = float(timestamp1)
        timestamp2 = float(timestamp2)
    except Exception as e:
        return {'success': False, 'error': f'Paramètres invalides: {str(e)}', 'comparison': {}}

    try:
        from Flask.modules.satellite.services.yolo_service import YOLOSatelliteDetector
        detector = YOLOSatelliteDetector()
        comparison = detector.compare_detections(layer_id, bbox, zoom, timestamp1, timestamp2)

        if comparison is None:
            return {'success': False, 'error': 'Données historiques non disponibles', 'comparison': {}}

        return {
            'success': True,
            'comparison': comparison,
            'timestamp1': timestamp1,
            'timestamp2': timestamp2
        }
    except Exception as e:
        logger.error(f"[YOLO] Erreur compare: {e}", exc_info=True)
        return {'success': False, 'error': str(e), 'comparison': {}}
