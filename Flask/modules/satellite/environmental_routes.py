"""
Routes API environnementales — eau, qualite air, ocean, neige.
Toutes les routes lisent depuis Redis (cache_only pattern).
Source upstream : Open-WX-API (localhost:5580), alimente par Celery.
+ Stress hydrique mondial via World Bank API (cache 24h).
"""

import logging
import requests as http_requests
import time
from flask import Blueprint, jsonify
from Flask.utils.redis_cache import redis_get, redis_set

logger = logging.getLogger(__name__)


def create_environmental_blueprint():
    """Cree le blueprint pour les routes environnementales."""
    env_bp = Blueprint('environmental', __name__)

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    @env_bp.route('/api/environmental/health')
    def env_health():
        """Etat du micro-service Open-WX-API et fraicheur des caches."""
        domains = {
            'water': redis_get('env:water:summary'),
            'airquality': redis_get('env:airquality:summary'),
            'ocean': redis_get('env:ocean:summary'),
            'snow': redis_get('env:snow:summary'),
        }

        status = {}
        for name, data in domains.items():
            if data and isinstance(data, dict):
                status[name] = {
                    'cached': True,
                    'timestamp': data.get('timestamp', ''),
                    'count': data.get('readings_count',
                                      data.get('stations_count', 0)),
                }
            else:
                status[name] = {'cached': False}

        # Tester la connexion au micro-service
        wx_available = False
        try:
            from Flask.modules.satellite.connectors.open_wx import OpenWxConnector
            health = OpenWxConnector(timeout=5).health_check()
            wx_available = health.get('available', False)
        except Exception:
            pass

        cached_count = sum(1 for s in status.values() if s.get('cached'))

        return jsonify({
            'success': True,
            'open_wx_api': wx_available,
            'domains': status,
            'cached_domains': cached_count,
            'total_domains': len(domains),
        })

    # ------------------------------------------------------------------
    # Water / Hydrologie
    # ------------------------------------------------------------------

    @env_bp.route('/api/environmental/water')
    def env_water():
        """Donnees hydrologiques USGS + NOAA CO-OPS."""
        data = redis_get('env:water:summary')
        if data:
            return jsonify({
                'success': True,
                'data': data,
                'source': 'USGS NWIS + NOAA CO-OPS via Open-WX-API',
            })
        return jsonify({
            'success': False,
            'error': 'Donnees hydrologiques pas encore en cache',
            'warming': True,
        }), 503

    # ------------------------------------------------------------------
    # Air Quality
    # ------------------------------------------------------------------

    @env_bp.route('/api/environmental/airquality')
    def env_airquality():
        """Qualite de l'air EPA AirNow + OpenAQ."""
        data = redis_get('env:airquality:summary')
        if data:
            return jsonify({
                'success': True,
                'data': data,
                'source': 'EPA AirNow + OpenAQ via Open-WX-API',
            })
        return jsonify({
            'success': False,
            'error': 'Qualite air pas encore en cache',
            'warming': True,
        }), 503

    # ------------------------------------------------------------------
    # Ocean
    # ------------------------------------------------------------------

    @env_bp.route('/api/environmental/ocean')
    def env_ocean():
        """Donnees oceaniques NDBC bouees."""
        data = redis_get('env:ocean:summary')
        if data:
            return jsonify({
                'success': True,
                'data': data,
                'source': 'NDBC buoys via Open-WX-API',
            })
        status = redis_get('env:ocean:status') or {}
        if status.get('success') is False:
            return jsonify({'success': False, 'error': f"NDBC : {status.get('error')}", 'at': status.get('at'),
                            'warming': False}), 503
        return jsonify({
            'success': False,
            'error': 'Donnees oceaniques pas encore en cache',
            'warming': True,
        }), 503

    # ------------------------------------------------------------------
    # Snowpack
    # ------------------------------------------------------------------

    @env_bp.route('/api/environmental/snow')
    def env_snow():
        """Manteau neigeux SNOTEL."""
        data = redis_get('env:snow:summary')
        if data:
            return jsonify({
                'success': True,
                'data': data,
                'source': 'SNOTEL via Open-WX-API',
            })
        return jsonify({
            'success': False,
            'error': 'Donnees neige pas encore en cache',
            'warming': True,
        }), 503

    # ------------------------------------------------------------------
    # Overview composite (Quant-Lab format)
    # ------------------------------------------------------------------

    @env_bp.route('/api/environmental/overview')
    def env_overview():
        """Vue composite des 4 domaines environnementaux."""
        water = redis_get('env:water:summary')
        air = redis_get('env:airquality:summary')
        ocean = redis_get('env:ocean:summary')
        snow = redis_get('env:snow:summary')

        if not water and not air and not ocean and not snow:
            return jsonify({
                'success': False,
                'warming': True,
                'error': 'Aucun domaine environnemental en cache',
            }), 503

        # Signaux OMEGA actifs
        signals = {}
        for sig_name in ('water_stress', 'air_quality',
                         'ocean_state', 'snowpack_anomaly'):
            sig = redis_get(f'omega:signal:{sig_name}')
            if sig:
                signals[sig_name] = {
                    'severity': sig.get('severity', 'unknown'),
                    'timestamp': sig.get('timestamp', ''),
                }

        overview = {
            'success': True,
            'water': _summarize(water, 'stations_count', 'critical'),
            'air_quality': _summarize(air, 'stations_count', 'alerts'),
            'ocean': _summarize(ocean, 'buoys_count', 'extremes'),
            'snow': _summarize(snow, 'stations_count', 'anomalies'),
            'omega_signals': signals,
            'source': 'Open-WX-API (USGS + EPA + NDBC + SNOTEL)',
        }

        return jsonify(overview)

    # ------------------------------------------------------------------
    # Stress hydrique mondial (World Bank)
    # ------------------------------------------------------------------

    @env_bp.route('/api/environmental/water-stress/global')
    def water_stress_global():
        """Stress hydrique mondial — tous pays, cache Redis 24h.
        Indicateurs:
          ER.H2O.FWST.ZS  = Freshwater withdrawal (% internal resources)
          ER.H2O.FWAG.ZS  = Agriculture water withdrawal (%)
          ER.H2O.FWIN.ZS  = Industry water withdrawal (%)
          ER.H2O.FWDM.ZS  = Domestic water withdrawal (%)
          SH.H2O.SMDW.ZS  = Safe drinking water (%)
        """
        cached = redis_get('env:water_stress:global')
        if cached and isinstance(cached, dict):
            return jsonify(cached)

        try:
            data = _fetch_wb_water_stress()
            if data and data.get('countries'):
                redis_set('env:water_stress:global', data, ttl=86400)
                return jsonify(data)
            return jsonify({'success': False, 'error': 'No data from World Bank',
                            'warming': True}), 503
        except Exception as e:
            logger.error(f'[WATER-STRESS] Fetch failed: {e}')
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @env_bp.route('/api/environmental/water-stress/country/<iso>')
    def water_stress_country(iso):
        """Detail stress hydrique pour un pays (ISO2 ou ISO3)."""
        cached = redis_get('env:water_stress:global')
        if not cached or not isinstance(cached, dict):
            return jsonify({'success': False, 'error': 'Global cache not ready',
                            'warming': True}), 503
        iso_up = iso.upper()
        countries = cached.get('countries', {})
        entry = countries.get(iso_up)
        if not entry:
            for k, v in countries.items():
                if v.get('iso3') == iso_up or v.get('name', '').upper() == iso_up:
                    entry = v
                    break
        if not entry:
            return jsonify({'success': False, 'error': f'No data for {iso}'}), 404
        return jsonify({'success': True, 'country': entry})

    return env_bp


def _fetch_wb_water_stress():
    """Fetch water stress indicators from World Bank API v2 for all countries."""
    WB_BASE = 'https://api.worldbank.org/v2'
    indicators = {
        'ER.H2O.FWST.ZS': 'stress_pct',
        'ER.H2O.FWAG.ZS': 'agriculture_pct',
        'ER.H2O.FWIN.ZS': 'industry_pct',
        'ER.H2O.FWDM.ZS': 'domestic_pct',
        'SH.H2O.SMDW.ZS': 'safe_water_pct',
    }

    # Aggregats WB a exclure (regions, groupes de revenus, monde)
    EXCLUDE_ISO2 = {
        '1A', '1W', '4E', '7E', '8S', 'B8', 'EU', 'F1', 'OE', 'S1', 'S2',
        'S3', 'S4', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'V1', 'V2', 'V3',
        'V4', 'XC', 'XD', 'XE', 'XF', 'XG', 'XH', 'XI', 'XJ', 'XK', 'XL',
        'XM', 'XN', 'XO', 'XP', 'XQ', 'XR', 'XS', 'XT', 'XU', 'XY', 'ZB',
        'ZF', 'ZG', 'ZH', 'ZI', 'ZJ', 'ZQ', 'ZT',
    }

    countries = {}  # iso2 -> {name, iso3, stress_pct, ...}

    for wb_code, field in indicators.items():
        try:
            url = f'{WB_BASE}/country/all/indicator/{wb_code}'
            params = {'format': 'json', 'per_page': 500, 'mrnev': 1}
            resp = http_requests.get(url, params=params, timeout=20)
            resp.raise_for_status()
            jdata = resp.json()

            if not isinstance(jdata, list) or len(jdata) < 2:
                continue

            for entry in (jdata[1] or []):
                val = entry.get('value')
                if val is None:
                    continue
                iso3 = entry.get('countryiso3code', '')
                iso2 = entry.get('country', {}).get('id', '')
                name = entry.get('country', {}).get('value', '')
                date_str = entry.get('date', '')

                # Filtrer aggregats
                if iso2 in EXCLUDE_ISO2 or len(iso2) > 3:
                    continue
                if not iso2:
                    continue

                if iso2 not in countries:
                    countries[iso2] = {'iso2': iso2, 'iso3': iso3,
                                       'name': name}
                countries[iso2][field] = round(float(val), 2)
                countries[iso2][f'{field}_year'] = date_str

            time.sleep(0.3)
        except Exception as e:
            logger.warning(f'[WATER-STRESS] Indicator {wb_code} failed: {e}')
            continue

    # Index par nom pour matching cote JS (TopoJSON n'a que name)
    by_name = {}
    for iso2, c in countries.items():
        n = c.get('name', '')
        if n:
            by_name[n] = iso2

    # Classifier severity
    critical = []
    high = []
    for iso, c in countries.items():
        stress = c.get('stress_pct')
        if stress is None:
            continue
        if stress > 100:
            c['severity'] = 'critical'
            critical.append({'iso': iso, 'name': c.get('name', ''),
                             'stress': stress})
        elif stress > 40:
            c['severity'] = 'high'
            high.append({'iso': iso, 'name': c.get('name', ''),
                         'stress': stress})
        elif stress > 20:
            c['severity'] = 'medium'
        else:
            c['severity'] = 'low'

    critical.sort(key=lambda x: x['stress'], reverse=True)
    high.sort(key=lambda x: x['stress'], reverse=True)

    return {
        'success': True,
        'countries': countries,
        'by_name': by_name,
        'count': len(countries),
        'critical': critical[:20],
        'high': high[:20],
        'timestamp': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'source': 'World Bank',
    }


def _summarize(data: dict, count_key: str, alert_key: str) -> dict:
    """Extrait un resume compact d'un domaine pour l'overview."""
    if not data or not isinstance(data, dict):
        return {'available': False}
    return {
        'available': True,
        'count': data.get(count_key, 0),
        'readings': data.get('readings_count', 0),
        'alerts': len(data.get(alert_key, [])),
        'stats': data.get('stats', {}),
        'timestamp': data.get('timestamp', ''),
    }
