"""
Routes Signaux Cartographiques — GeoJSON pour couches carte strategique

Expose les endpoints /api/signals/* pour les couches de signaux faibles
sur la carte geopol_map.js :
- GET /api/signals/conflicts/geojson    -> Conflits armes GDELT + ACLED
- GET /api/signals/rss-geo/geojson      -> Articles RSS geolocalises par pays
- GET /api/signals/market-anomalies/geojson -> Anomalies de marche (z-score)
- GET /api/signals/health               -> Sante des sources de signaux
"""

import logging
import time
import threading
from flask import Blueprint, jsonify, request
from datetime import datetime

logger = logging.getLogger(__name__)

# Cache simple pour eviter les appels repetitifs (TTL 5 min)
_signals_cache = {}
_CACHE_TTL = 1800  # 30 min — GDELT est sensible au rate-limiting

# --------------------------------------------------------------------------
# Redis helpers (cross-workers) — tier-2 SQLite fallback
# --------------------------------------------------------------------------
from Flask.utils.redis_cache import redis_get as _map_redis_get, redis_set as _map_redis_set

# Coordonnees pays — source unique via module geo_coding
from .geo_coding import COUNTRY_COORDS

# ------------------------------------------------------------------
# Singleton ACLEDHDXConnector — cache 6h persiste entre requêtes
# ------------------------------------------------------------------
_hdx_connector = None
_hdx_lock = threading.Lock()

# Constantes ACLED (déplacées hors de _fetch_acled pour réutilisation)
_ACLED_HDX_TO_ISO2 = {
    'Ukraine': 'UA', 'Sudan': 'SD', 'Palestine': 'PS',
    'Myanmar': 'MM', 'DR Congo': 'CD', 'Ethiopia': 'ET',
    'Somalia': 'SO', 'Mali': 'ML', 'Nigeria': 'NG',
    'Yemen': 'YE', 'Syria': 'SY', 'Afghanistan': 'AF',
    'Iraq': 'IQ', 'Iran': 'IR', 'Haiti': 'HT',
    'Burkina Faso': 'BF', 'Niger': 'NE', 'South Sudan': 'SS',
    'Mozambique': 'MZ', 'Libya': 'LY',
}
_ACLED_PRIORITY = [
    'Ukraine', 'Palestine', 'Sudan', 'Myanmar',
    'DR Congo', 'Ethiopia', 'Yemen', 'Syria',
    'Somalia', 'Nigeria', 'Mali', 'Afghanistan',
]


def _get_acled_hdx():
    """Retourne le singleton ACLEDHDXConnector (thread-safe)."""
    global _hdx_connector
    with _hdx_lock:
        if _hdx_connector is None:
            from Flask.security_governance.acled_hdx_connector import ACLEDHDXConnector
            _hdx_connector = ACLEDHDXConnector()
    return _hdx_connector


def _prewarm_acled_hdx():
    """Pré-charge ACLED HDX en arrière-plan au démarrage."""
    try:
        hdx = _get_acled_hdx()
        hdx.get_recent_conflicts(months=1, countries=_ACLED_PRIORITY)
        logger.info("[SIGNALS] ACLED HDX pré-chargé au démarrage")
    except Exception as e:
        logger.warning(f"[SIGNALS] ACLED HDX pré-chargement échoué: {e}")

# Couleurs par type d'evenement conflit
CONFLICT_COLORS = {
    'Battles': '#ef4444',
    'Explosions/Remote violence': '#f97316',
    'Violence against civilians': '#dc2626',
    'Protests': '#eab308',
    'Riots': '#f59e0b',
    'Strategic developments': '#6366f1',
    'Other conflict': '#a855f7',
}

# Couleurs par source
SOURCE_COLORS = {
    'GDELT': '#3b82f6',
    'ACLED': '#ef4444',
}


def _get_cached(key):
    cached = _signals_cache.get(key)
    if cached and (time.time() - cached['ts']) < _CACHE_TTL:
        return cached['data']
    return None


def _set_cached(key, data):
    _signals_cache[key] = {'data': data, 'ts': time.time()}


# ── Redis helpers (cross-workers) — aliased from shared module ────────────────
from Flask.utils.redis_cache import redis_get as _redis_get, redis_set as _redis_set


def create_signals_routes() -> Blueprint:
    """
    Blueprint /api/signals pour les couches de signaux faibles cartographiques.
    """
    bp = Blueprint('geopol_signals', __name__, url_prefix='/api/signals')

    # ------------------------------------------------------------------
    # GET /api/signals/conflicts/geojson?days=7&limit=200
    # Lecture RÉSILIENTE uniquement — JAMAIS d'appel API depuis /map
    # Sources Redis : map:conflicts:geojson (Celery), sec:acled:recent,
    #                 sec:gdelt:recent_news:48_30, sec:local_conflicts
    # ------------------------------------------------------------------
    @bp.route('/conflicts/geojson')
    def get_conflicts_geojson():
        days = request.args.get('days', 7, type=int)
        limit = request.args.get('limit', 200, type=int)
        days = max(1, min(days, 30))
        limit = max(10, min(limit, 500))

        cache_key = f"conflicts_{days}_{limit}"
        cached = _get_cached(cache_key)
        if cached:
            return jsonify(cached)

        features = []
        source_stats = {}

        # 1. Redis map:conflicts:geojson (pré-calculé par Celery toutes les 30 min)
        redis_data = _map_redis_get('map:conflicts:geojson')
        if redis_data and redis_data.get('features'):
            # Filtrer null island [0,0] et doublons même coords
            seen_coords = set()
            for f in redis_data['features'][:limit]:
                coords = f.get('geometry', {}).get('coordinates', [0, 0])
                if abs(coords[0]) < 0.01 and abs(coords[1]) < 0.01:
                    continue  # null island
                key = (round(coords[0], 1), round(coords[1], 1))
                if key in seen_coords:
                    continue
                seen_coords.add(key)
                features.append(f)
            source_stats['celery_snapshot'] = {'status': 'ok', 'count': len(features)}

        # 2. sec:acled:recent (Security module, events avec lat/lon)
        if not features:
            acled_data = _map_redis_get('sec:acled:recent')
            if acled_data and acled_data.get('success'):
                for ev in acled_data.get('events', [])[:limit]:
                    lat = ev.get('latitude', 0)
                    lon = ev.get('longitude', 0)
                    country = ev.get('country', '')
                    if lat == 0 and lon == 0:
                        coords = COUNTRY_COORDS.get(country, [0, 0])
                        lat, lon = coords
                    if lat == 0 and lon == 0:
                        continue
                    event_type = ev.get('event_type', 'Other conflict')
                    features.append({
                        'type': 'Feature',
                        'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                        'properties': {
                            'id': ev.get('id', f'acled_{country}'),
                            'source': ev.get('source', 'ACLED/UCDP'),
                            'event_type': event_type,
                            'title': ev.get('notes', ev.get('description', country)),
                            'country': country,
                            'date': ev.get('event_date', ''),
                            'fatalities': ev.get('fatalities', 0) or 0,
                            'confidence': 0.9,
                            'color': CONFLICT_COLORS.get(event_type, '#a855f7'),
                            'url': '', 'actors': '',
                        }
                    })
                source_stats['acled_recent'] = {'status': 'ok', 'count': len(features)}

        # 3. sec:gdelt:recent_news (GDELT + RSS, country-based)
        gdelt_news = _map_redis_get('sec:gdelt:recent_news:48_30')
        if gdelt_news and gdelt_news.get('success'):
            seen_countries = {f['properties'].get('country') for f in features}
            for ev in gdelt_news.get('events', []):
                country = ev.get('country', '')
                if not country or country in ('?', 'Unknown'):
                    continue
                coords = COUNTRY_COORDS.get(country)
                if not coords:
                    continue
                lat, lon = coords
                event_type = ev.get('event_type', 'Strategic developments')
                features.append({
                    'type': 'Feature',
                    'geometry': {'type': 'Point', 'coordinates': [lon + 0.2, lat + 0.2]},
                    'properties': {
                        'id': f'gdelt_{country}_{ev.get("date", "")}',
                        'source': ev.get('data_source', 'GDELT'),
                        'event_type': event_type,
                        'title': ev.get('description', ''),
                        'country': country,
                        'date': ev.get('date', ''),
                        'fatalities': 0,
                        'confidence': 0.7,
                        'color': CONFLICT_COLORS.get(event_type, '#6366f1'),
                        'url': ev.get('source_url', ''), 'actors': '',
                    }
                })
            gdelt_count = gdelt_news.get('total', 0)
            source_stats['gdelt_news'] = {'status': 'ok', 'count': gdelt_count}

        # 4. Toujours ajouter les local-conflicts RSS (SpaCy NER, pre-calcule par Celery)
        #    Pas en fallback — ces tensions RSS completent GDELT/ACLED
        local = _map_redis_get('sec:local_conflicts:7_1')
        if local and local.get('features'):
            # Deduplication par coordonnees (eviter les doublons avec GDELT)
            existing_coords = set()
            for f in features:
                coords = f.get('geometry', {}).get('coordinates')
                if coords:
                    existing_coords.add((round(coords[0], 2), round(coords[1], 2)))
            local_added = 0
            for lf in local['features'][:limit]:
                coords = lf.get('geometry', {}).get('coordinates')
                if coords:
                    key = (round(coords[0], 2), round(coords[1], 2))
                    if key in existing_coords:
                        continue
                features.append(lf)
                local_added += 1
            source_stats['local_conflicts'] = {'status': 'ok', 'count': local_added}

        result = {
            'type': 'FeatureCollection',
            'features': features[:limit],
            'metadata': {
                'total': len(features),
                'days': days,
                'sources': source_stats,
                'timestamp': datetime.utcnow().isoformat(),
            }
        }
        _set_cached(cache_key, result)
        return jsonify(result)

    # ------------------------------------------------------------------
    # GET /api/signals/rss-geo/geojson?days=7&limit=100
    # Articles RSS geolocalises par pays detected
    # ------------------------------------------------------------------
    @bp.route('/rss-geo/geojson')
    def get_rss_geo_geojson():
        days = request.args.get('days', 7, type=int)
        limit = request.args.get('limit', 100, type=int)
        days = max(1, min(days, 30))
        limit = max(10, min(limit, 300))

        cache_key = f"rss_geo_{days}_{limit}"
        redis_key = f"map:rss_geo:geojson:{days}:{limit}"

        # 1. Redis first (cross-workers, TTL 30 min)
        redis_cached = _map_redis_get(redis_key)
        if redis_cached:
            return jsonify(redis_cached)

        # 2. In-process cache fallback
        cached = _get_cached(cache_key)
        if cached:
            return jsonify(cached)

        features = []
        country_counts = {}

        try:
            from flask import current_app
            from datetime import timedelta

            db_manager = current_app.config.get('db_manager')
            if not db_manager:
                return jsonify({'type': 'FeatureCollection', 'features': [],
                                'metadata': {'error': 'db_manager not available'}})

            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

            # Requête simple — classification pays côté Python (plus portable que CASE SQL)
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, title, feed_url, pub_date FROM articles "
                "WHERE pub_date >= ? ORDER BY pub_date DESC LIMIT ?",
                (cutoff, limit * 3)
            )
            rows = cursor.fetchall()
            conn.close()

            # Classification pays via dictionnaire (FR+EN, titres + feed_url)
            _COUNTRY_KEYWORDS = {
                'FR': ['france', 'paris', 'macron', 'élysée', 'elysee'],
                'US': ['états-unis', 'etats-unis', 'usa', 'trump', 'biden', 'washington', 'united states', 'america'],
                'CN': ['chine', 'china', 'pékin', 'beijing', 'xi jinping'],
                'RU': ['russie', 'russia', 'moscou', 'moscow', 'poutine', 'putin', 'kremlin'],
                'UA': ['ukraine', 'kiev', 'kyiv', 'zelensky'],
                'DE': ['allemagne', 'germany', 'berlin', 'scholz'],
                'GB': ['royaume-uni', 'united kingdom', 'london', 'londres', 'britain'],
                'JP': ['japon', 'japan', 'tokyo'],
                'IN': ['inde', 'india', 'modi', 'new delhi'],
                'BR': ['brésil', 'bresil', 'brazil', 'brasilia', 'lula'],
                'IR': ['iran', 'téhéran', 'tehran'],
                'IL': ['israël', 'israel', 'netanyahu', 'gaza'],
                'PS': ['palestine', 'gaza', 'hamas', 'cisjordanie'],
                'TR': ['turquie', 'turkey', 'ankara', 'erdogan'],
                'SY': ['syrie', 'syria', 'damas'],
                'IQ': ['irak', 'iraq', 'bagdad'],
                'EG': ['égypte', 'egypte', 'egypt', 'le caire', 'cairo'],
                'NG': ['nigeria', 'lagos', 'abuja'],
                'ZA': ['afrique du sud', 'south africa', 'pretoria'],
                'ML': ['mali', 'bamako'],
                'SN': ['sénégal', 'senegal', 'dakar'],
                'CI': ["côte d'ivoire", 'ivory coast', 'abidjan'],
                'CM': ['cameroun', 'cameroon', 'yaoundé'],
                'CD': ['congo', 'kinshasa', 'rdc'],
                'SD': ['soudan', 'sudan', 'khartoum'],
                'ET': ['éthiopie', 'ethiopie', 'ethiopia'],
                'YE': ['yémen', 'yemen', 'sanaa', 'houthis'],
                'AF': ['afghanistan', 'kaboul', 'kabul', 'taliban'],
                'KR': ['corée du sud', 'south korea', 'séoul', 'seoul'],
                'KP': ['corée du nord', 'north korea', 'pyongyang'],
                'MX': ['mexique', 'mexico'],
                'CO': ['colombie', 'colombia', 'bogota'],
                'VE': ['venezuela', 'caracas', 'maduro'],
                'TW': ['taïwan', 'taiwan', 'taipei'],
                'SA': ['arabie saoudite', 'saudi', 'riyad'],
                'PL': ['pologne', 'poland', 'varsovie'],
                'CA': ['canada', 'ottawa', 'trudeau'],
                'AU': ['australie', 'australia', 'canberra'],
            }

            for row in rows:
                title = (row[1] or '').lower()
                feed = (row[2] or '').lower()
                text = f"{title} {feed}"

                detected = None
                for iso, keywords in _COUNTRY_KEYWORDS.items():
                    if any(kw in text for kw in keywords):
                        detected = iso
                        break

                if not detected or detected not in COUNTRY_COORDS:
                    continue

                if detected not in country_counts:
                    country_counts[detected] = {'count': 0, 'titles': [], 'latest': None}

                country_counts[detected]['count'] += 1
                if len(country_counts[detected]['titles']) < 3:
                    country_counts[detected]['titles'].append((row[1] or '')[:80])
                if not country_counts[detected]['latest']:
                    country_counts[detected]['latest'] = row[3]

            for country, info in country_counts.items():
                lat, lon = COUNTRY_COORDS[country]
                lat += 0.3
                lon += 0.3
                intensity = min(1.0, info['count'] / 20.0)
                features.append({
                    'type': 'Feature',
                    'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                    'properties': {
                        'country': country,
                        'article_count': info['count'],
                        'intensity': round(intensity, 2),
                        'recent_titles': info['titles'],
                        'latest_date': info['latest'],
                        'radius': max(6, min(20, 6 + info['count'])),
                        'color': _rss_intensity_color(intensity),
                    }
                })

        except Exception as e:
            logger.error(f"[SIGNALS] RSS geo error: {e}")

        result = {
            'type': 'FeatureCollection',
            'features': features,
            'metadata': {
                'countries': len(features),
                'total_articles': sum(c['count'] for c in country_counts.values()),
                'days': days,
                'timestamp': datetime.utcnow().isoformat(),
            }
        }
        # Stocker en Redis (cross-workers, TTL 1800s) ET in-process
        _map_redis_set(redis_key, result, 1800)
        _set_cached(cache_key, result)
        return jsonify(result)

    # ------------------------------------------------------------------
    # GET /api/signals/market-anomalies/geojson
    # Anomalies de prix (z-score) geolocalisees par pays producteur
    # ------------------------------------------------------------------
    @bp.route('/market-anomalies/geojson')
    def get_market_anomalies_geojson():
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
        if not force_refresh:
            redis_data = _map_redis_get('map:market_anomalies:geojson')
            if redis_data:
                return jsonify(redis_data)
        cache_key = "market_anomalies"
        cached = _get_cached(cache_key)
        if cached:
            return jsonify(cached)

        # Cache froid — déclencher Celery UNE SEULE FOIS (verrou dedup Redis)
        # NE PAS appeler yfinance/PriceVolatilityIndicator dans gunicorn : le calcul vit dans
        # modules/geopolitical/market_anomalies.py, appelé par la tâche fetch_market_anomalies_snapshot
        try:
            from Flask.utils.redis_cache import redis_conn as _rc
            _r = _rc()
            if _r and _r.set('map:market_anomalies:queued', '1', nx=True, ex=120):
                from Flask.tasks.scheduled_tasks import fetch_market_anomalies_snapshot
                fetch_market_anomalies_snapshot.apply_async(queue='celery')
                logger.info("[SIGNALS] Cache froid market-anomalies — tâche Celery déclenchée (verrou 120s)")
            else:
                logger.debug("[SIGNALS] market-anomalies déjà en queue — skip (verrou actif)")
        except Exception as e:
            logger.warning(f"[SIGNALS] Impossible de déclencher Celery market-anomalies: {e}")
        return jsonify({
            'type': 'FeatureCollection', 'features': [],
            'metadata': {'status': 'warming', 'message': 'Données en cours de calcul — rechargez dans 60s'}
        })

    # ------------------------------------------------------------------
    # GET /api/signals/local-conflicts/geojson?days=7&min_articles=2
    # Conflits détectés localement via RSS + SpaCy NER
    # ------------------------------------------------------------------
    @bp.route('/local-conflicts/geojson')
    def get_local_conflicts_geojson():
        days = request.args.get('days', 7, type=int)
        min_articles = request.args.get('min_articles', 1, type=int)
        days = max(1, min(days, 30))
        min_articles = max(1, min(min_articles, 10))

        cache_key = f"local_conflicts_{days}_{min_articles}"
        redis_key  = f"sec:local_conflicts:{days}_{min_articles}"

        # 1. Redis cross-workers (pré-calculé par Celery toutes les 30 min)
        redis_cached = _redis_get(redis_key)
        if redis_cached:
            _set_cached(cache_key, redis_cached)
            return jsonify(redis_cached)

        # 2. Fallback : clé pré-calculée la plus proche (Celery ne fait que 7_1 et 14_1)
        for fallback_days in (7, 14):
            fallback_key = f"sec:local_conflicts:{fallback_days}_1"
            fallback = _redis_get(fallback_key)
            if fallback:
                _set_cached(cache_key, fallback)
                return jsonify(fallback)

        # 3. Cache in-memory (même worker, hot path)
        cached = _get_cached(cache_key)
        if cached:
            return jsonify(cached)

        # 4. Cache froid — déclencher Celery UNE SEULE FOIS via verrou Redis (dedup)
        try:
            from Flask.utils.redis_cache import redis_conn as _rc
            _r = _rc()
            lock_key = f"sec:local_conflicts:queued:{days}_{min_articles}"
            if _r and _r.set(lock_key, '1', nx=True, ex=120):
                from Flask.tasks.security_tasks import refresh_local_conflicts
                refresh_local_conflicts.apply_async(queue='celery')
                logger.info("[SIGNALS] Cache froid local-conflicts — tâche Celery déclenchée (verrou 120s)")
        except Exception as e:
            logger.warning(f"[SIGNALS] Impossible de déclencher Celery local-conflicts: {e}")
        return jsonify({
            'type': 'FeatureCollection', 'features': [],
            'metadata': {'status': 'warming', 'message': 'Données en cours de calcul — rechargez dans 30s'}
        })

    # ------------------------------------------------------------------
    # GET /api/signals/death-stats?days=7&calendar=1
    # ------------------------------------------------------------------
    @bp.route('/death-stats')
    def get_death_stats():
        days = request.args.get('days', 7, type=int)
        days = max(1, min(days, 90))
        calendar = request.args.get('calendar', None, type=int)
        force = request.args.get('force', 0, type=int)

        # ── Redis cache_only (Celery pré-calcule) ──
        if not force:
            redis_key = None
            if calendar:
                period = request.args.get('period', 'month', type=str)
                redis_key = f"sec:death:cal_{period}"
            else:
                _days_map = {1: 'sec:death:day1', 7: 'sec:death:days7', 30: 'sec:death:days30'}
                redis_key = _days_map.get(days)

            if redis_key:
                cached = _map_redis_get(redis_key)
                if cached:
                    return jsonify(cached)

        # ── Fallback : in-memory cache ou calcul live ──
        from Flask.modules.geopolitical.conflict_detector import ConflictDetector
        from flask import current_app

        db_manager = current_app.config.get('db_manager')

        if db_manager:
            detector = ConflictDetector(db_manager=db_manager)
        else:
            import os
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
            db_path = os.path.join(project_root, 'instance', 'rss_analyzer.db')
            if not os.path.exists(db_path):
                return jsonify({'success': False, 'error': 'RSS database not found'})
            detector = ConflictDetector(db_path=db_path)

        if calendar:
            period = request.args.get('period', 'month', type=str)
            cache_key = f"death_cal_{period}"
            cached = _get_cached(cache_key)
            if cached:
                return jsonify(cached)
            try:
                result = detector.get_calendar_death_stats(period=period)
                result['success'] = True
                _set_cached(cache_key, result)
                return jsonify(result)
            except Exception as e:
                logger.error(f"[SIGNALS] Calendar death stats error: {e}")
                return jsonify({'success': False, 'error': str(e)})
        else:
            cache_key = f"death_stats_{days}"
            cached = _get_cached(cache_key)
            if cached:
                return jsonify(cached)
            try:
                result = detector.get_death_stats(days=days)
                result['success'] = True
                _set_cached(cache_key, result)
                return jsonify(result)
            except Exception as e:
                logger.error(f"[SIGNALS] Death stats error: {e}")
                return jsonify({'success': False, 'error': str(e)})

    # ------------------------------------------------------------------
    # GET /api/signals/health
    # ------------------------------------------------------------------
    @bp.route('/health')
    def signals_health():
        sources = {}

        # GDELT
        try:
            from flask import current_app
            c = current_app.config.get('gdelt_structured_connector')
            if c:
                hc = c.health_check()
                sources['gdelt'] = {
                    'status': hc.get('status', 'unknown'),
                    'type': 'conflict',
                    'api_mode': hc.get('api_mode', 'events'),
                    'latency_ms': hc.get('latency_ms'),
                    'records_returned': hc.get('records_returned'),
                    'tone_coverage': hc.get('tone_coverage'),
                    'geo_coverage': hc.get('geo_coverage'),
                }
            else:
                sources['gdelt'] = {'status': 'unavailable', 'error': 'connector not initialized'}
        except Exception as e:
            sources['gdelt'] = {'status': 'unavailable', 'error': str(e)}

        # ACLED (via HDX — sans auth)
        try:
            from Flask.security_governance.acled_hdx_connector import ACLEDHDXConnector
            sources['acled'] = {
                'status': 'available',
                'type': 'conflict',
                'source': 'ACLED via HDX (données officielles, sans auth)',
                'hotspot_countries': 12,
            }
        except Exception as e:
            sources['acled'] = {'status': 'unavailable', 'error': str(e)}

        # RSS DB
        try:
            import os
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
            db_path = os.path.join(project_root, 'instance', 'rss_analyzer.db')
            sources['rss'] = {
                'status': 'available' if os.path.exists(db_path) else 'no_database',
                'type': 'articles',
            }
        except Exception as e:
            sources['rss'] = {'status': 'unavailable', 'error': str(e)}

        # Market / FluxStrategiques
        try:
            from Flask.fluxStrategiques.indicators.price_volatility import PriceVolatilityIndicator
            sources['market'] = {'status': 'available', 'type': 'economic'}
        except Exception as e:
            sources['market'] = {'status': 'unavailable', 'error': str(e)}

        # WHO
        try:
            from .connectors.who import who_connector
            health = who_connector.health_check()
            sources['who'] = {'status': health.get('status', 'unknown'), 'type': 'health'}
        except Exception as e:
            sources['who'] = {'status': 'unavailable', 'error': str(e)}

        # Safecast
        try:
            from .connectors.safecast import safecast_connector
            health = safecast_connector.health_check()
            sources['safecast'] = {'status': health.get('status', 'unknown'), 'type': 'radiation'}
        except Exception as e:
            sources['safecast'] = {'status': 'unavailable', 'error': str(e)}

        return jsonify({
            'success': True,
            'sources': sources,
            'timestamp': datetime.utcnow().isoformat(),
        })

    # ------------------------------------------------------------------
    # GET /api/signals/who/geojson?max=50
    # ------------------------------------------------------------------
    @bp.route('/who/geojson')
    def get_who_alerts_geojson():
        """Alertes sanitaires OMS géolocalisées (Disease Outbreak News)."""
        max_items = request.args.get('max', 50, type=int)
        max_items = max(5, min(max_items, 200))
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        # Redis-first pour max=50 (params par défaut)
        if not force_refresh and max_items == 50:
            redis_data = _map_redis_get('map:who:geojson')
            if redis_data:
                return jsonify(redis_data)

        cache_key = f'who_{max_items}'
        cached = _get_cached(cache_key)
        if cached:
            return jsonify(cached)

        try:
            from .connectors.who import who_connector
            geojson = who_connector.get_alerts_geojson(max_items=max_items)
            result = {
                'success': True,
                'type':    'FeatureCollection',
                **geojson,
            }
            _set_cached(cache_key, result)
            if max_items == 50:
                _map_redis_set('map:who:geojson', result, 7200)
            return jsonify(result)
        except Exception as e:
            logger.error('[WHO] Erreur route /who/geojson: %s', e)
            return jsonify({'success': False, 'error': str(e), 'type': 'FeatureCollection', 'features': []}), 500

    # ------------------------------------------------------------------
    # GET /api/signals/radiation/geojson?bbox=&anomalies_only=false&limit=200
    # ------------------------------------------------------------------
    @bp.route('/radiation/geojson')
    def get_radiation_geojson():
        """Mesures radiologiques Safecast géolocalisées."""
        bbox          = request.args.get('bbox')
        anomalies_only = request.args.get('anomalies_only', 'false').lower() == 'true'
        limit         = request.args.get('limit', 200, type=int)
        limit         = max(10, min(limit, 500))
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        # Redis-first pour params par défaut (pas de bbox, anomalies_only=false, limit=200)
        if not force_refresh and not bbox and not anomalies_only and limit == 200:
            redis_data = _map_redis_get('map:safecast:geojson')
            if redis_data:
                return jsonify(redis_data)

        cache_key = f'radiation_{bbox}_{anomalies_only}_{limit}'
        cached = _get_cached(cache_key)
        if cached:
            return jsonify(cached)

        try:
            from .connectors.safecast import safecast_connector
            geojson = safecast_connector.get_measurements_geojson(
                bbox=bbox, limit=limit, anomalies_only=anomalies_only
            )
            result = {
                'success': True,
                'type':    'FeatureCollection',
                **geojson,
            }
            _set_cached(cache_key, result)
            if not bbox and not anomalies_only and limit == 200:
                _map_redis_set('map:safecast:geojson', result, 3600)
            return jsonify(result)
        except Exception as e:
            logger.error('[SAFECAST] Erreur route /radiation/geojson: %s', e)
            return jsonify({'success': False, 'error': str(e), 'type': 'FeatureCollection', 'features': []}), 500

    return bp


def _rss_intensity_color(intensity: float) -> str:
    """Couleur selon l'intensite de couverture RSS (0-1)."""
    if intensity < 0.15:
        return '#22d3ee'   # Cyan - faible couverture
    if intensity < 0.35:
        return '#3b82f6'   # Bleu
    if intensity < 0.55:
        return '#8b5cf6'   # Violet
    if intensity < 0.75:
        return '#f59e0b'   # Ambre
    return '#ef4444'       # Rouge - forte couverture
