"""
Routes câbles sous-marins — TeleGeography (CC BY-SA 4.0 non-commercial)
Cache 7 jours dans geopol.db (table submarine_cables_cache).
"""

import json
import logging
import sqlite3
from datetime import datetime

import requests
from flask import Blueprint, current_app, jsonify

logger = logging.getLogger(__name__)

_TELEGEOGRAPHY_CABLES_GEO   = 'https://www.submarinecablemap.com/api/v3/cable/cable-geo.json'
_TELEGEOGRAPHY_CABLES_META  = 'https://www.submarinecablemap.com/api/v3/cable/all.json'
_TELEGEOGRAPHY_LANDINGS_GEO = 'https://www.submarinecablemap.com/api/v3/landing-point/landing-point-geo.json'

_CACHE_TTL_SECONDS = 7 * 24 * 3600  # 7 jours


def _get_db_path():
    try:
        return current_app.instance_path + '/geopol.db'
    except Exception:
        return 'instance/geopol.db'


def _ensure_table(conn):
    conn.execute('''
        CREATE TABLE IF NOT EXISTS submarine_cables_cache (
            cache_key     TEXT PRIMARY KEY,
            data_json     TEXT NOT NULL,
            feature_count INTEGER NOT NULL DEFAULT 0,
            fetched_at    TEXT NOT NULL
        )
    ''')
    conn.commit()


def _read_cache(db_path, key):
    try:
        with sqlite3.connect(db_path, timeout=10) as conn:
            _ensure_table(conn)
            row = conn.execute(
                'SELECT data_json, fetched_at FROM submarine_cables_cache WHERE cache_key=?',
                (key,)
            ).fetchone()
            if not row:
                return None
            age = (datetime.utcnow() - datetime.fromisoformat(row[1])).total_seconds()
            if age > _CACHE_TTL_SECONDS:
                return None
            return json.loads(row[0])
    except Exception as e:
        logger.warning(f'[Cables] Cache read error: {e}')
        return None


def _write_cache(db_path, key, data):
    try:
        data_json = json.dumps(data, ensure_ascii=False)
        n = len(data.get('features', []))
        with sqlite3.connect(db_path, timeout=10) as conn:
            _ensure_table(conn)
            conn.execute(
                '''INSERT OR REPLACE INTO submarine_cables_cache
                   (cache_key, data_json, feature_count, fetched_at) VALUES (?,?,?,?)''',
                (key, data_json, n, datetime.utcnow().isoformat())
            )
            conn.commit()
        logger.info(f'[Cables] Cache écrit : {key} ({n} features)')
    except Exception as e:
        logger.warning(f'[Cables] Cache write error: {e}')


def _fetch_cables_geojson():
    """Fetch + merge câbles GeoJSON et métadonnées TeleGeography."""
    r_geo = requests.get(_TELEGEOGRAPHY_CABLES_GEO, timeout=30)
    r_geo.raise_for_status()
    geo = r_geo.json()

    r_meta = requests.get(_TELEGEOGRAPHY_CABLES_META, timeout=30)
    r_meta.raise_for_status()
    meta_list = r_meta.json()

    meta_by_id = {}
    if isinstance(meta_list, list):
        for m in meta_list:
            if isinstance(m, dict) and m.get('id'):
                meta_by_id[m['id']] = m

    for feat in geo.get('features', []):
        props = feat.get('properties') or {}
        cable_id = props.get('id') or props.get('cable_id') or ''
        m = meta_by_id.get(cable_id, {})
        owners = m.get('owners', [])
        if isinstance(owners, list):
            owners = ', '.join(str(o) for o in owners)
        props.update({
            'name':     m.get('name', cable_id) or cable_id,
            'color':    m.get('color') or props.get('color') or '#4db6ff',
            'owners':   owners,
            'rfs':      str(m.get('rfs', '')),
            'length_km': m.get('length', ''),
            'cable_url': m.get('url', ''),
        })
        feat['properties'] = props

    geo['attribution'] = 'Source: TeleGeography submarinecablemap.com — CC BY-SA 4.0 non-commercial'
    return geo


def _fetch_landing_points():
    """Fetch points d'atterrage GeoJSON TeleGeography."""
    r = requests.get(_TELEGEOGRAPHY_LANDINGS_GEO, timeout=30)
    r.raise_for_status()
    data = r.json()
    data['attribution'] = 'Source: TeleGeography submarinecablemap.com — CC BY-SA 4.0 non-commercial'
    return data


def create_submarine_cables_routes():
    bp = Blueprint('submarine_cables', __name__)

    @bp.route('/api/geopol/submarine-cables/geojson')
    def cables_geojson():
        db_path = _get_db_path()
        cached = _read_cache(db_path, 'cables_geojson')
        if cached:
            return jsonify(cached)
        try:
            data = _fetch_cables_geojson()
            _write_cache(db_path, 'cables_geojson', data)
            return jsonify(data)
        except Exception as e:
            logger.error(f'[Cables] Fetch error: {e}', exc_info=True)
            return jsonify({'error': str(e), 'features': []}), 502

    @bp.route('/api/geopol/submarine-cables/landing-points/geojson')
    def landing_points_geojson():
        db_path = _get_db_path()
        cached = _read_cache(db_path, 'landing_points_geojson')
        if cached:
            return jsonify(cached)
        try:
            data = _fetch_landing_points()
            _write_cache(db_path, 'landing_points_geojson', data)
            return jsonify(data)
        except Exception as e:
            logger.error(f'[Cables] Landing points fetch error: {e}', exc_info=True)
            return jsonify({'error': str(e), 'features': []}), 502

    return bp
