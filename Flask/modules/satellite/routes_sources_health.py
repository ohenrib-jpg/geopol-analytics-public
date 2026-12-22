"""
Route de la santé mesurée des sources du panneau satellite (audit satellite de décembre 2026, 0.6 ; défaut B6).

- GET /satellite/api/sources/health   état de NASA FIRMS (par satellite), EUMETView (Sentinel-3A, 3B, MTG), NASA GIBS
                                      (par couche), ESA WorldCover (tuile témoin) et Copernicus (jeton du serveur et
                                      dernière tuile demandée par le serveur),
                                      chacun avec ce qui a été mesuré et quand ; mis en cache 5 min. Le jeton Copernicus
                                      n'en sort jamais.

Les diagnostics sont dans `source_health.py` (testés sans Flask, Redis ni réseau).
"""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from flask import Blueprint, jsonify

from .routes_firms import GRID_KEY, STATUS_KEY
from .source_health import (assemble, copernicus_health, eumetview_health, firms_health, gibs_health,
                            worldcover_health)

logger = logging.getLogger(__name__)

CACHE_TTL_S = 300
CDSE_TOKEN_KEY = 'sat:cdse:token'        # écrit par Flask.tasks.yolo_tasks.refresh_cdse_token
CDSE_STATUS_KEY = 'sat:cdse:status'      # idem : dernier renouvellement
CDSE_TILES_KEY = 'sat:cdse:tiles:last'   # écrit par la route des tuiles Copernicus (services/copernicus_tiles.py)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _read(key: str):
    try:
        from Flask.utils.redis_cache import redis_get
        return redis_get(key)
    except Exception as e:
        logger.debug(f"[SOURCES] lecture {key} impossible : {e.__class__.__name__}")
        return None


def _eumetview(service):
    if service is None:
        return None
    try:
        return service.get_health()
    except Exception as e:
        logger.warning(f"[SOURCES] santé EUMETView illisible : {e.__class__.__name__}")
        return None


def _worldcover(service):
    if service is None:
        return None
    try:
        return service.get_tile_template()
    except Exception as e:
        logger.warning(f"[SOURCES] santé WorldCover illisible : {e.__class__.__name__}")
        return None


def create_sources_health_blueprint(firms_service, eumetview_service, gibs_service, layer_catalog,
                                    copernicus_configured: bool, worldcover_service=None):
    bp = Blueprint('satellite_sources_health', __name__, url_prefix='/satellite/api/sources')
    cache = {'at': 0.0, 'body': None}
    lock = threading.Lock()

    @bp.route('/health')
    def health():
        try:
            with lock:
                if cache['body'] is not None and time.time() - cache['at'] < CACHE_TTL_S:
                    return jsonify(cache['body'])
            now = _utcnow()
            # EUMETView, GIBS et WorldCover sont sondés en même temps : tous attendent le réseau (≈ 2 à 5 s à froid).
            with ThreadPoolExecutor(max_workers=3) as pool:
                eumet_job = pool.submit(_eumetview, eumetview_service)
                gibs_job = pool.submit(gibs_health, gibs_service,
                                       layer_catalog.get_all_layers() if layer_catalog else {})
                wc_job = pool.submit(_worldcover, worldcover_service)
                eumet, gibs, worldcover = eumet_job.result(), gibs_job.result(), wc_job.result()
            sources = {
                'firms': firms_health(_read(GRID_KEY), _read(STATUS_KEY),
                                      bool(getattr(firms_service, 'api_available', False)), now),
                'eumetview': eumetview_health(eumet),
                'gibs': gibs,
                'worldcover': worldcover_health(worldcover),
                'copernicus': copernicus_health(bool(copernicus_configured), _read(CDSE_TOKEN_KEY),
                                                _read(CDSE_STATUS_KEY), now, tiles=_read(CDSE_TILES_KEY)),
            }
            body = assemble(sources, now)
            with lock:
                cache.update(at=time.time(), body=body)
            return jsonify(body)
        except Exception as e:
            logger.error(f"[SOURCES] Erreur /health: {e.__class__.__name__}")
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    return bp
