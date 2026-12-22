"""
Taches Celery pour l'ingestion de donnees environnementales.
Source : Open-WX-API (micro-service localhost:5580).
Domaines : eau/hydrologie, qualite de l'air, ocean, neige/manteau neigeux.
"""

import logging
import time
from datetime import datetime, timezone
from functools import wraps
from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_set, redis_get, redis_conn

logger = logging.getLogger(__name__)


# ============================================================================
# HELPER — verrou dedup Redis
# ============================================================================

def _task_dedup(lock_ttl=300):
    """Skip la tache si une instance identique est deja en cours."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            lock_key = f"celery:lock:{fn.__name__}"
            _redis = None
            acquired = True
            try:
                _redis = redis_conn()
                if _redis:
                    acquired = _redis.set(lock_key, '1', nx=True, ex=lock_ttl)
                    if not acquired:
                        logger.info("[ENV] Skip %s (deja en cours)", fn.__name__)
                        return {'skipped': True, 'reason': 'dedup'}
            except Exception:
                pass
            try:
                return fn(*args, **kwargs)
            finally:
                if _redis and acquired:
                    try:
                        _redis.delete(lock_key)
                    except Exception:
                        pass
        return wrapper
    return decorator


# ============================================================================
# TACHE 1 — Fetch Water / Hydrologie (USGS + NOAA CO-OPS)
# ============================================================================

@celery_app.task(name='geopol.env.fetch_water',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=300)
def fetch_env_water():
    """Recupere les donnees hydrologiques et stocke dans Redis.

    Redis keys:
    - env:water:summary  → resume national (TTL 30m)
    """
    from Flask.modules.satellite.connectors.open_wx import OpenWxConnector

    try:
        connector = OpenWxConnector(timeout=15)
        summary = connector.fetch_water_summary()

        if not summary or not summary.get('readings_count'):
            logger.warning("[ENV:WATER] Aucune donnee recuperee")
            return {'success': False, 'error': 'empty'}

        redis_set('env:water:summary', summary, 1800)  # TTL 30m

        logger.info("[ENV:WATER] %d stations, %d readings, %d critiques",
                    summary.get('stations_count', 0),
                    summary.get('readings_count', 0),
                    len(summary.get('critical', [])))

        return {
            'success': True,
            'stations': summary.get('stations_count', 0),
            'readings': summary.get('readings_count', 0),
            'critical': len(summary.get('critical', [])),
        }

    except Exception as e:
        logger.exception("[ENV:WATER] fetch_env_water echec: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TACHE 2 — Fetch Air Quality (EPA AirNow + OpenAQ)
# ============================================================================

@celery_app.task(name='geopol.env.fetch_airquality',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=300)
def fetch_env_airquality():
    """Recupere les donnees qualite de l'air.

    Redis keys:
    - env:airquality:summary  → resume AQI (TTL 1h)
    """
    from Flask.modules.satellite.connectors.open_wx import OpenWxConnector

    try:
        connector = OpenWxConnector(timeout=15)
        summary = connector.fetch_air_quality_summary()

        if not summary or not summary.get('readings_count'):
            logger.warning("[ENV:AIR] Aucune donnee recuperee")
            return {'success': False, 'error': 'empty'}

        redis_set('env:airquality:summary', summary, 3600)  # TTL 1h

        logger.info("[ENV:AIR] %d stations, %d readings, %d alertes",
                    summary.get('stations_count', 0),
                    summary.get('readings_count', 0),
                    len(summary.get('alerts', [])))

        return {
            'success': True,
            'stations': summary.get('stations_count', 0),
            'readings': summary.get('readings_count', 0),
            'alerts': len(summary.get('alerts', [])),
        }

    except Exception as e:
        logger.exception("[ENV:AIR] fetch_env_airquality echec: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TACHE 3 — Fetch Ocean (NDBC bouees)
# ============================================================================

@celery_app.task(name='geopol.env.fetch_ocean',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=300)
def fetch_env_ocean():
    """Recupere les donnees oceaniques (bouees NDBC).

    Redis keys:
    - env:ocean:summary  → etat de mer (TTL 1h)
    """
    from Flask.modules.satellite.connectors import ndbc
    from Flask.modules.satellite.connectors.open_wx import OpenWxConnector

    try:
        # NDBC lu directement (lot 8, 20/12/2026) : le service local Open-WX listait les bouées sans en lire aucune
        # fiche (A18). Open-WX reste un repli, avec sa raison d'échec si les deux échouent.
        summary = ndbc.fetch_ocean_summary()
        if not summary.get('readings_count'):
            direct_error = summary.get('error')
            summary = OpenWxConnector(timeout=15).fetch_ocean_summary()
            if not summary.get('readings_count') and direct_error:
                summary = {**summary, 'error': f"{direct_error} ; repli Open-WX : {summary.get('error')}"}

        if not summary or not summary.get('readings_count'):
            reason = (summary or {}).get('error') or 'aucune donnee recuperee'
            logger.warning("[ENV:OCEAN] %s", reason)
            # L'echec se dit : la page affiche la raison au lieu d'attendre indefiniment
            redis_set('env:ocean:status', {'success': False, 'error': reason,
                                           'at': datetime.now(timezone.utc).isoformat()}, 7200)
            return {'success': False, 'error': reason}

        redis_set('env:ocean:summary', summary, 3600)  # TTL 1h
        redis_set('env:ocean:status', {'success': True, 'at': summary.get('timestamp')}, 7200)

        logger.info("[ENV:OCEAN] %d bouees, %d readings, %d extremes",
                    summary.get('buoys_count', 0),
                    summary.get('readings_count', 0),
                    len(summary.get('extremes', [])))

        return {
            'success': True,
            'buoys': summary.get('buoys_count', 0),
            'readings': summary.get('readings_count', 0),
            'extremes': len(summary.get('extremes', [])),
        }

    except Exception as e:
        logger.exception("[ENV:OCEAN] fetch_env_ocean echec: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TACHE 4 — Fetch Snowpack / SNOTEL
# ============================================================================

@celery_app.task(name='geopol.env.fetch_snow',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=300)
def fetch_env_snow():
    """Recupere les donnees manteau neigeux (SNOTEL).

    Redis keys:
    - env:snow:summary  → SWE + profondeur (TTL 6h)
    """
    from Flask.modules.satellite.connectors.open_wx import OpenWxConnector

    try:
        connector = OpenWxConnector(timeout=15)
        summary = connector.fetch_snow_summary()

        if not summary or not summary.get('readings_count'):
            logger.warning("[ENV:SNOW] Aucune donnee recuperee")
            return {'success': False, 'error': 'empty'}

        redis_set('env:snow:summary', summary, 21600)  # TTL 6h

        logger.info("[ENV:SNOW] %d stations, %d readings",
                    summary.get('stations_count', 0),
                    summary.get('readings_count', 0))

        return {
            'success': True,
            'stations': summary.get('stations_count', 0),
            'readings': summary.get('readings_count', 0),
        }

    except Exception as e:
        logger.exception("[ENV:SNOW] fetch_env_snow echec: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TACHE 5 — Compute signaux OMEGA environnementaux
# ============================================================================

@celery_app.task(name='geopol.env.compute_signals',
                 soft_time_limit=120, time_limit=180)
@_task_dedup(lock_ttl=300)
def compute_env_signals():
    """Analyse les summaries et genere des signaux OMEGA.

    Redis keys:
    - omega:signal:water_stress      → stress hydrique / crue (TTL 6h)
    - omega:signal:air_quality       → AQI dangereux (TTL 3h)
    - omega:signal:ocean_state       → conditions extremes (TTL 3h)
    - omega:signal:snowpack_anomaly  → anomalie SWE (TTL 12h)
    """
    signals_generated = []

    try:
        now = datetime.utcnow().isoformat()

        # --- Signal eau ---
        water = redis_get('env:water:summary')
        if water and water.get('critical'):
            criticals = water['critical']
            severity = 'warning'
            if len(criticals) >= 5:
                severity = 'critical'

            low_flows = [c for c in criticals if c.get('alert') == 'low_flow']
            high_levels = [c for c in criticals if c.get('alert') == 'high_level']

            signal = {
                'type': 'water_stress',
                'severity': severity,
                'low_flow_count': len(low_flows),
                'high_level_count': len(high_levels),
                'total_critical': len(criticals),
                'sample_stations': [c.get('name', c.get('station_id', ''))
                                    for c in criticals[:5]],
                'timestamp': now,
            }
            redis_set('omega:signal:water_stress', signal, 21600)
            signals_generated.append('water_stress')

        # --- Signal qualite air ---
        air = redis_get('env:airquality:summary')
        if air and air.get('alerts'):
            alerts = air['alerts']
            max_severity = max((a.get('severity', '') for a in alerts),
                               key=lambda x: {'moderate': 1, 'unhealthy': 2,
                                              'hazardous': 3}.get(x, 0),
                               default='moderate')

            signal = {
                'type': 'air_quality',
                'severity': max_severity,
                'alerts_count': len(alerts),
                'zones_affected': list(set(a.get('state', '') for a in alerts))[:10],
                'max_value': max((a.get('value', 0) for a in alerts), default=0),
                'dominant_pollutant': alerts[0].get('parameter', '') if alerts else '',
                'timestamp': now,
            }
            redis_set('omega:signal:air_quality', signal, 10800)
            signals_generated.append('air_quality')

        # --- Signal ocean ---
        ocean = redis_get('env:ocean:summary')
        if ocean and ocean.get('extremes'):
            extremes = ocean['extremes']
            severity = 'warning'
            if len(extremes) >= 3:
                severity = 'severe'

            signal = {
                'type': 'ocean_state',
                'severity': severity,
                'extremes_count': len(extremes),
                'max_wave_m': ocean.get('stats', {}).get('max_wave_height_m'),
                'max_wind_ms': ocean.get('stats', {}).get('max_wind_ms'),
                'avg_sst_c': ocean.get('stats', {}).get('avg_sst_c'),
                'timestamp': now,
            }
            redis_set('omega:signal:ocean_state', signal, 10800)
            signals_generated.append('ocean_state')

        # --- Signal neige ---
        snow = redis_get('env:snow:summary')
        if snow and snow.get('stats'):
            stats = snow['stats']
            # Anomalie si SWE tres bas (< 2 inches en saison)
            avg_swe = stats.get('avg_swe_inches', 0)
            if avg_swe is not None and avg_swe < 2.0:
                signal = {
                    'type': 'snowpack_anomaly',
                    'severity': 'warning',
                    'avg_swe_inches': avg_swe,
                    'max_swe_inches': stats.get('max_swe_inches', 0),
                    'stations_count': stats.get('station_count', 0),
                    'detail': 'SWE below seasonal threshold',
                    'timestamp': now,
                }
                redis_set('omega:signal:snowpack_anomaly', signal, 43200)
                signals_generated.append('snowpack_anomaly')

        logger.info("[ENV:SIGNALS] %d signaux generes: %s",
                    len(signals_generated), ', '.join(signals_generated))

        return {
            'success': True,
            'signals': signals_generated,
        }

    except Exception as e:
        logger.exception("[ENV:SIGNALS] compute_env_signals echec: %s", e)
        return {'success': False, 'error': str(e)}
