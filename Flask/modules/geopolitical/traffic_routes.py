"""
Routes overlays mobilité — Trafic Aérien & Maritime
Expose les routes /api/geopol/air-traffic/* et /api/geopol/maritime-traffic/*
en délégant aux classes overlay de Flask/geopol_data/overlays/.
"""

import logging
from flask import Blueprint, jsonify, request
from Flask.utils.access import login_quota

logger = logging.getLogger(__name__)

# Bounding boxes prédéfinies pour le trafic aérien
# Format OpenSky : lamin,lamax,lomin,lomax
AIR_TRAFFIC_BBOXES = {
    'world':          None,               # pas de bbox = mondial (échantillon gratuit)
    'europe':         (35, 60, -10, 30),
    'north_america':  (25, 55, -130, -60),
    'middle_east':    (15, 45, 30, 65),
    'asia':           (10, 50, 100, 145),
}

# Bounding boxes prédéfinies pour le trafic maritime
# Format overlay : "min_lat,max_lat,min_lon,max_lon"
# Couverture mondiale par découpage océanique/mer régionale
MARITIME_BBOXES = {
    # ── Europe ───────────────────────────────────────────────
    'mediterranean':    '30,46,-6,36',
    'english_channel':  '49,52,-5,3',
    'north_sea':        '51,62,-5,10',
    'baltic':           '53,66,10,30',
    'black_sea':        '40,47,27,42',
    'norwegian_sea':    '62,72,-5,20',
    # ── Moyen-Orient & Afrique ───────────────────────────────
    'red_sea':          '12,30,32,44',
    'persian_gulf':     '23,31,47,57',
    'gulf_of_aden':     '10,16,42,52',
    'mozambique':       '-27,-10,30,45',
    # ── Atlantique ───────────────────────────────────────────
    'north_atlantic':   '40,60,-60,-5',
    'south_atlantic':   '-40,0,-40,15',
    'caribbean':        '8,25,-90,-58',
    'gulf_of_mexico':   '18,31,-98,-80',
    'gulf_of_guinea':   '-5,8,-10,12',
    # ── Asie-Pacifique ───────────────────────────────────────
    'south_china_sea':  '0,25,105,122',
    'east_china_sea':   '24,35,120,132',
    'sea_of_japan':     '33,52,127,142',
    'malacca':          '-2,8,96,106',
    'north_pacific':    '30,55,140,180',
    'south_pacific':    '-40,0,150,180',
    # ── Océan Indien ─────────────────────────────────────────
    'indian_ocean':     '-30,25,40,90',
    'bay_of_bengal':    '5,23,78,100',
    # ── Amériques ────────────────────────────────────────────
    'west_coast_us':    '30,50,-130,-115',
    'east_coast_us':    '25,45,-82,-65',
    # ── Arctique & Antarctique ───────────────────────────────
    'arctic':           '65,80,-60,60',
}


def create_air_traffic_routes() -> Blueprint:
    """
    Blueprint geopol_air_traffic  →  prefix /api/geopol

    GET /air-traffic/geojson
        Snapshot mondial filtré : transpondeurs N/A, avions militaires, zones noires.
        Données OpenSky Network via Redis (Celery pre-compute).
    """
    bp = Blueprint('geopol_air_traffic', __name__, url_prefix='/api/geopol')

    # Pays/origines typiquement militaires
    _MILITARY_ORIGINS = {
        'united states', 'usa', 'russia', 'china', 'france', 'united kingdom',
        'israel', 'turkey', 'india', 'pakistan', 'iran', 'saudi arabia',
        'germany', 'italy', 'japan', 'south korea', 'australia',
    }
    # Préfixes callsign militaires connus
    _MILITARY_PREFIXES = (
        'RCH', 'JAKE', 'DUKE', 'REACH', 'EVAC', 'CASA', 'RRR',  # USAF
        'NAV', 'NAVY',  # US Navy
        'RFR', 'FAF', 'CTM', 'COTAM',  # France
        'RRF', 'RAF',  # UK
        'GAF', 'GERM',  # Allemagne
        'IAF', 'IDF',  # Israël/Inde
        'SUI', 'HKG',  # divers mil
    )

    def _is_military(callsign, origin):
        """Détecte les vols militaires (callsign + patterns)."""
        cs = (callsign or '').upper().strip()
        if not cs or cs == 'N/A':
            return False
        # Préfixes militaires
        for pfx in _MILITARY_PREFIXES:
            if cs.startswith(pfx):
                return True
        # Callsigns sans indicatif compagnie standard (pas de lettres-chiffres type AFA1234)
        # Les militaires utilisent souvent des mots (REACH23, DUKE45, etc.)
        if any(c.isdigit() for c in cs) and any(c.isalpha() for c in cs):
            # Vérifier si c'est un format OACI standard (3 lettres + chiffres)
            alpha_part = ''.join(c for c in cs if c.isalpha())
            if len(alpha_part) >= 3 and len(alpha_part) <= 4:
                return False  # Probablement civil (AFA1234, BAW567)
        return False

    def _is_notable(feature):
        """Filtre les avions notables : N/A, militaire, ou sans squawk."""
        p = feature.get('properties', {})
        cs = (p.get('callsign') or '').strip()
        origin = (p.get('origin_country') or '').lower()

        # 1. Transpondeur N/A / callsign vide = intéressant
        if not cs or cs == 'N/A' or cs == '?':
            p['air_category'] = 'no_transponder'
            p['air_color'] = '#888888'
            return True

        # 2. Avion militaire
        if _is_military(cs, origin):
            p['air_category'] = 'military'
            p['air_color'] = '#ff4444'
            return True

        # 3. Squawk codes d'urgence/intérêt (si disponible)
        squawk = p.get('squawk', '')
        if squawk in ('7500', '7600', '7700'):  # hijack, comms, emergency
            p['air_category'] = 'emergency'
            p['air_color'] = '#ff0000'
            return True

        return False

    @bp.route('/air-traffic/geojson')
    def get_air_traffic():
        try:
            import redis as _redis
            import json as _json
            r = _redis.Redis(host='localhost', port=6379, db=0, socket_timeout=2)

            cached = r.get('opensky:world')
            if cached:
                geojson = _json.loads(cached)
                all_features = geojson.get('features', [])
                notable = [f for f in all_features if _is_notable(f)]
                geojson['features'] = notable
                geojson['source'] = 'cache'
                geojson['total_aircraft'] = len(all_features)
                geojson['notable_count'] = len(notable)
                logger.info(f"[AIR TRAFFIC] {len(notable)} notables / {len(all_features)} total (Redis)")
                return jsonify(geojson)

        except Exception as exc:
            logger.debug(f"[AIR TRAFFIC] Redis indisponible: {exc}")

        # Cache froid → déclencher Celery
        try:
            import redis as _rlib
            _r = _rlib.Redis(host='localhost', port=6379, db=0, decode_responses=True)
            if _r.set('map:opensky:queued', '1', nx=True, ex=120):
                from Flask.tasks.scheduled_tasks import opensky_snapshot
                opensky_snapshot.apply_async(queue='celery')
                logger.info("[AIR TRAFFIC] Cache froid — tâche Celery déclenchée")
        except Exception as e:
            logger.warning(f"[AIR TRAFFIC] Celery trigger: {e}")
        return jsonify({'type': 'FeatureCollection', 'features': [],
                        'source': 'warming',
                        'message': 'Données en cours de collecte — rechargez dans 15s'})

    @bp.route('/air-traffic/refresh', methods=['POST'])
    @login_quota('query')
    def refresh_air_traffic():
        """Déclenche un snapshot OpenSky immédiat (fraîcheur on-demand au toggle)"""
        try:
            from Flask.tasks.scheduled_tasks import opensky_snapshot
            task = opensky_snapshot.delay()
            return jsonify({
                'success': True,
                'queued': True,
                'task_id': task.id,
                'message': 'Snapshot OpenSky en cours (~15s)'
            }), 202
        except Exception as e:
            logger.warning(f"[AIR TRAFFIC] Refresh Celery échoué: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return bp


def create_maritime_traffic_routes() -> Blueprint:
    """
    Blueprint geopol_maritime_traffic  →  prefix /api/geopol

    GET /maritime-traffic/geojson
        Snapshot mondial AIS — tous les navires des 12 passages stratégiques.
        Pas de filtrage par zone (AIS couvre uniquement les choke points).

    GET /maritime-traffic/health
        État du connecteur AIS (vessel_count, connected, status…)
    """
    bp = Blueprint('geopol_maritime_traffic', __name__, url_prefix='/api/geopol')

    @bp.route('/maritime-traffic/geojson')
    def get_maritime_traffic():
        # ── Priorité 1 : snapshot Redis complet (alimenté par Celery) ────────
        try:
            import redis
            import json as _json
            r = redis.Redis(host='localhost', port=6379, db=0, socket_timeout=2)
            cached = r.get('ais:geojson')
            if cached:
                geojson = _json.loads(cached)
                features = geojson.get('features', [])
                if features:
                    geojson['source'] = 'aisstream'
                    geojson['vessel_count'] = len(features)
                    logger.info('[AIS] %d navires — snapshot mondial (Redis)', len(features))
                    return jsonify(geojson)
                logger.debug('[AIS] Redis cache vide (0 navires)')
        except Exception as exc:
            logger.debug('[AIS] Redis indisponible: %s', exc)

        # ── Priorité 2 : cache froid — déclencher Celery ────────────────────
        try:
            import redis as _rlib
            _r = _rlib.Redis(host='localhost', port=6379, db=0, decode_responses=True)
            if _r.set('map:ais:queued', '1', nx=True, ex=120):
                from Flask.tasks.scheduled_tasks import ais_snapshot
                ais_snapshot.apply_async(queue='stream')
                logger.info("[AIS] Cache froid — tâche Celery déclenchée")
        except Exception as e:
            logger.warning(f"[AIS] Celery trigger: {e}")

        return jsonify({'type': 'FeatureCollection', 'features': [],
                        'vessel_count': 0, 'source': 'warming',
                        'message': 'Connexion AIS en cours — rechargez dans 30s'})

    @bp.route('/maritime-traffic/health')
    def maritime_health():
        try:
            import redis
            import json as _json
            r = redis.Redis(host='localhost', port=6379, db=0, socket_timeout=2)
            cached = r.get('ais:health')
            if cached:
                health = _json.loads(cached)
                health['source'] = 'aisstream'
                health['cache'] = 'redis'
                return jsonify(health)
        except Exception:
            pass
        return jsonify({'status': 'no_cache', 'source': 'mock',
                        'vessel_count': 0, 'connected': False,
                        'cache': 'none'})

    return bp
