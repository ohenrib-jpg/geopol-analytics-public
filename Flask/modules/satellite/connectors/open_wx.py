"""
Connecteur Open-WX-API — donnees environnementales (eau, air, ocean, neige).
Interroge le micro-service self-hosted sur localhost:5580.
Endpoints V1 par source (pas V2 qui agregre et bloque).
"""

import logging
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

import requests

logger = logging.getLogger(__name__)


def _num(value) -> Optional[float]:
    """Nombre, ou nombre en texte ; « MM » (manquant chez NDBC), vide ou illisible : None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value == value else None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _pick(d, *keys):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return None


def _first_list(data, keys):
    if isinstance(data, list):
        return data
    for k in keys:
        v = data.get(k) if isinstance(data, dict) else None
        if isinstance(v, list):
            return v
    return []


class OpenWxConnector:
    """Connecteur unifie pour les 4 domaines environnementaux.

    Sources V1 utilisees :
    - /api/usgs/stations, /api/usgs/stations/{id}/readings
    - /api/noaa_water/coops/stations/{id}/readings
    - /api/noaa_weather/ndbc/stations, /api/noaa_weather/ndbc/stations/{id}
    - /api/specialty/snotel/stations/{triplet}/readings
    """

    BASE_URL = 'http://127.0.0.1:5580'
    TIMEOUT = 20

    # Circuit breaker
    _MAX_FAILURES = 5
    _COOLDOWN_S = 300

    def __init__(self, base_url: str = None, timeout: int = 20):
        self.base_url = base_url or self.BASE_URL
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (environmental-intelligence)',
            'Accept': 'application/json',
        })
        self._consecutive_failures = 0
        self._circuit_open_until = 0

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    def health_check(self) -> Dict:
        """Verifie si open-wx-api est operationnel (health non-bloquant)."""
        try:
            resp = self._session.get(
                f'{self.base_url}/api/v2/health',
                timeout=8
            )
            if resp.status_code == 200:
                return {'available': True, 'data': resp.json()}
            return {'available': False, 'status': resp.status_code}
        except Exception as e:
            return {'available': False, 'error': str(e)}

    # ==================================================================
    # WATER / HYDROLOGIE — USGS NWIS + NOAA CO-OPS
    # ==================================================================

    def fetch_water_summary(self, states: List[str] = None,
                            max_stations: int = 30) -> Dict:
        """Resume hydrologique via endpoints V1 USGS.

        Args:
            states: codes d'etat US (ex: ['CA', 'TX', 'OR']). Defaut: mix representatif.
            max_stations: nombre max de stations a sonder pour readings.
        """
        if not states:
            states = ['CA', 'TX', 'OR', 'CO', 'FL', 'NY', 'WA']

        all_stations = []
        for state in states:
            stations = self._get(f'/api/usgs/stations', {'state': state, 'limit': 20})
            if stations and isinstance(stations, dict):
                all_stations.extend(stations.get('stations', []))
            time.sleep(0.3)

        if not all_stations:
            return {}

        # Sonder les readings pour un echantillon
        sample = all_stations[:max_stations]
        all_readings = []
        flows = []
        levels = []
        critical = []

        for s in sample:
            sid = s.get('id', '')
            if not sid:
                continue
            data = self._get(f'/api/usgs/stations/{sid}/readings')
            if not data or not isinstance(data, dict):
                continue

            readings = data.get('readings', [])
            if not readings:
                continue

            # Dernier reading par parametre
            latest_by_param = {}
            for r in readings:
                param = r.get('parameter', '')
                if param not in latest_by_param:
                    latest_by_param[param] = r

            for param, r in latest_by_param.items():
                val = r.get('value')
                if val is None:
                    continue

                entry = {
                    'station_id': sid,
                    'name': s.get('name', ''),
                    'lat': s.get('lat'),
                    'lon': s.get('lon'),
                    'parameter': param,
                    'value': val,
                    'unit': r.get('unit', ''),
                    'timestamp': str(r.get('timestamp', '')),
                    'source': 'usgs',
                }
                all_readings.append(entry)

                param_lower = param.lower()
                if 'discharge' in param_lower or 'flow' in param_lower:
                    flows.append(val)
                    if val < 1.0:
                        entry['alert'] = 'low_flow'
                        critical.append(entry)
                elif 'gage' in param_lower or 'height' in param_lower:
                    levels.append(val)
                    if val > 20.0:
                        entry['alert'] = 'high_level'
                        critical.append(entry)

            time.sleep(0.2)

        stats = {}
        if flows:
            stats['min_flow_cfs'] = round(min(flows), 2)
            stats['max_flow_cfs'] = round(max(flows), 2)
            stats['avg_flow_cfs'] = round(sum(flows) / len(flows), 2)
            stats['flow_count'] = len(flows)
        if levels:
            stats['min_level_ft'] = round(min(levels), 2)
            stats['max_level_ft'] = round(max(levels), 2)
            stats['level_count'] = len(levels)

        logger.info('[OPEN-WX] Water: %d stations, %d readings, %d critical',
                    len(all_stations), len(all_readings), len(critical))

        return {
            'stations_count': len(all_stations),
            'readings_count': len(all_readings),
            'readings': all_readings[:200],
            'stats': stats,
            'critical': critical[:50],
            'states_sampled': states,
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }

    # ==================================================================
    # OCEAN — NDBC bouees
    # ==================================================================

    def fetch_ocean_summary(self, max_buoys: int = 25) -> Dict:
        """Resume oceanique via NDBC bouees (endpoint V1).

        En cas d'echec, rend {'error': raison} (jamais un resume vide sans raison). Les valeurs NDBC arrivent souvent
        en texte (« 12.3 », « MM » = manquante) : un nombre en texte est lu, « MM » ou illisible reste absent.
        """
        data = self._get('/api/noaa_weather/ndbc/stations', {'limit': 200})
        if not data or not isinstance(data, (dict, list)):
            return {'error': 'liste des bouees NDBC indisponible (Open-WX-API ne repond pas ou rend autre chose '
                             'que du JSON)'}

        stations = _first_list(data, ('stations', 'data', 'results', 'items'))
        if not stations:
            keys = sorted(data)[:10] if isinstance(data, dict) else 'liste vide'
            return {'error': f'aucune bouee dans la reponse NDBC (cles : {keys})'}

        # Filtrer les bouees avec coords valides
        valid_buoys = [s for s in stations if _num(_pick(s, 'lat', 'latitude')) or _num(_pick(s, 'lon', 'longitude'))]
        if not valid_buoys:
            valid_buoys = stations

        sample = valid_buoys[:max_buoys]
        reading_list = []
        sst_vals = []
        wave_vals = []
        wind_vals = []
        extremes = []
        details_ok = 0

        for s in sample:
            sid = str(_pick(s, 'id', 'station_id', 'stationId') or '')
            if not sid:
                continue

            # NDBC: /stations/{id} retourne station + latest readings
            buoy_data = self._get(f'/api/noaa_weather/ndbc/stations/{sid}')
            if not buoy_data or not isinstance(buoy_data, dict):
                continue
            details_ok += 1

            # Les readings sont dans 'readings' / 'observations', ou 'latest' / 'latest_observation' (dict)
            readings = list(_first_list(buoy_data, ('readings', 'observations')) or [])
            latest = _pick(buoy_data, 'latest', 'latest_observation', 'latest_reading') or {}

            # Si pas de readings explicites, extraire du latest
            if not readings and isinstance(latest, dict):
                for param, val in latest.items():
                    if _num(val) is None:
                        continue
                    readings.append({'parameter': param, 'value': val, 'unit': '', 'source': 'ndbc'})

            for r in readings:
                val = _num(r.get('value'))
                if val is None:
                    continue

                param = str(r.get('parameter', '')).lower()
                entry = {
                    'buoy_id': sid,
                    'name': s.get('name', ''),
                    'lat': _num(_pick(s, 'lat', 'latitude')),
                    'lon': _num(_pick(s, 'lon', 'longitude')),
                    'parameter': r.get('parameter', ''),
                    'value': val,
                    'unit': r.get('unit', ''),
                }
                reading_list.append(entry)

                if 'sea_surface_temp' in param or 'sst' in param or 'wtmp' in param or 'water_temp' in param:
                    sst_vals.append(val)
                elif 'wave_height' in param or 'wvht' in param:
                    wave_vals.append(val)
                    if val > 4.0:
                        entry['alert'] = 'high_waves'
                        extremes.append(entry)
                elif 'wind_speed' in param or 'wspd' in param:
                    wind_vals.append(val)
                    if val > 25.0:
                        entry['alert'] = 'high_wind'
                        extremes.append(entry)

            time.sleep(0.2)

        if not reading_list:
            return {'error': f'{len(stations)} bouees listees, {details_ok}/{len(sample)} fiches lues, aucune mesure '
                             'numerique (format des mesures a verifier)', 'buoys_count': len(valid_buoys)}

        stats = {}
        if sst_vals:
            stats['avg_sst_c'] = round(sum(sst_vals) / len(sst_vals), 1)
            stats['sst_count'] = len(sst_vals)
        if wave_vals:
            stats['max_wave_height_m'] = round(max(wave_vals), 1)
            stats['avg_wave_height_m'] = round(sum(wave_vals) / len(wave_vals), 1)
        if wind_vals:
            stats['max_wind_ms'] = round(max(wind_vals), 1)

        logger.info('[OPEN-WX] Ocean: %d buoys, %d readings, %d extremes',
                    len(sample), len(reading_list), len(extremes))

        return {
            'buoys_count': len(valid_buoys),
            'sampled': len(sample),
            'readings_count': len(reading_list),
            'readings': reading_list[:150],
            'stats': stats,
            'extremes': extremes[:20],
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }

    # ==================================================================
    # SNOWPACK / SNOTEL
    # ==================================================================

    def fetch_snow_summary(self) -> Dict:
        """Resume manteau neigeux via SNOTEL (endpoint V1).

        Note: SNOTEL peut etre lent, timeout tolere.
        """
        # Lister les stations SNOTEL
        data = self._get('/api/specialty/snotel/stations',
                         params={'limit': 50}, timeout=30)
        if not data:
            # Fallback : essayer l'endpoint climate
            data = self._get('/api/climate/snotel/stations',
                             params={'limit': 50}, timeout=30)
        if not data or not isinstance(data, dict):
            return {}

        stations = data.get('stations', [])
        if not stations:
            return {}

        sample = stations[:20]
        reading_list = []
        swe_vals = []

        for s in sample:
            sid = s.get('id', '')
            if not sid:
                continue

            r_data = self._get(
                f'/api/specialty/snotel/stations/{sid}/readings',
                timeout=15
            )
            if not r_data or not isinstance(r_data, dict):
                continue

            readings = r_data.get('readings', [])
            # Dernier reading par parametre
            latest_by_param = {}
            for r in readings:
                param = r.get('parameter', '')
                if param not in latest_by_param:
                    latest_by_param[param] = r

            for param, r in latest_by_param.items():
                val = r.get('value')
                if val is None:
                    continue

                entry = {
                    'station_id': sid,
                    'name': s.get('name', ''),
                    'lat': s.get('lat'),
                    'lon': s.get('lon'),
                    'elevation': s.get('elevation'),
                    'parameter': param,
                    'value': val,
                    'unit': r.get('unit', ''),
                    'timestamp': str(r.get('timestamp', '')),
                }
                reading_list.append(entry)

                param_lower = param.lower()
                if 'swe' in param_lower or 'snow water' in param_lower:
                    swe_vals.append(val)
                    entry['swe_inches'] = val

            time.sleep(0.3)

        stats = {}
        if swe_vals:
            stats['avg_swe_inches'] = round(sum(swe_vals) / len(swe_vals), 1)
            stats['max_swe_inches'] = round(max(swe_vals), 1)
            stats['min_swe_inches'] = round(min(swe_vals), 1)
            stats['station_count'] = len(swe_vals)

        logger.info('[OPEN-WX] Snow: %d stations, %d readings',
                    len(sample), len(reading_list))

        return {
            'stations_count': len(stations),
            'sampled': len(sample),
            'readings_count': len(reading_list),
            'readings': reading_list[:150],
            'stats': stats,
            'anomalies': [],
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }

    # ==================================================================
    # AIR QUALITY — utilise unified/readings (seul endpoint AQ viable)
    # ==================================================================

    def fetch_air_quality_summary(self) -> Dict:
        """Resume qualite air.

        Tente /api/unified/readings/current avec filtre air_quality.
        Fallback: pas de donnees (sources AQ nécessitent souvent des clés API).
        """
        data = self._get('/api/unified/readings/current',
                         params={'category': 'air_quality', 'limit': 100},
                         timeout=30)

        if not data:
            # Pas de source AQ active sans cle API — retourner vide proprement
            logger.info('[OPEN-WX] Air quality: aucune source disponible')
            return {}

        readings_raw = []
        if isinstance(data, dict):
            readings_raw = data.get('readings', data.get('results', []))
        elif isinstance(data, list):
            readings_raw = data

        if not readings_raw:
            return {}

        reading_list = []
        by_zone = {}
        alerts = []

        for r in readings_raw:
            val = r.get('value')
            if val is None:
                continue

            param = r.get('parameter', '').upper()
            entry = {
                'station_id': r.get('station_id', ''),
                'parameter': param,
                'value': val,
                'unit': r.get('unit', ''),
                'timestamp': str(r.get('timestamp', '')),
                'source': r.get('source', ''),
            }
            reading_list.append(entry)

            zone = r.get('state', 'unknown')
            if param in ('AQI', 'PM25', 'PM2.5'):
                by_zone.setdefault(zone, []).append(val)

            if (param == 'AQI' and val > 100) or (param in ('PM25', 'PM2.5') and val > 35):
                severity = 'moderate'
                if val > 200 or (param in ('PM25', 'PM2.5') and val > 55):
                    severity = 'unhealthy'
                if val > 300 or (param in ('PM25', 'PM2.5') and val > 150):
                    severity = 'hazardous'
                entry['severity'] = severity
                alerts.append(entry)

        zone_avgs = {z: round(sum(v) / len(v), 1) for z, v in by_zone.items()}

        logger.info('[OPEN-WX] Air quality: %d readings, %d alerts',
                    len(reading_list), len(alerts))

        return {
            'stations_count': len(set(r.get('station_id') for r in reading_list)),
            'readings_count': len(reading_list),
            'readings': reading_list[:200],
            'by_zone': zone_avgs,
            'alerts': alerts[:30],
            'timestamp': datetime.now(timezone.utc).isoformat(),
        }

    # ==================================================================
    # Internal — HTTP helper
    # ==================================================================

    def _get(self, path: str, params: Dict = None,
             timeout: int = None) -> Optional[Dict]:
        """GET sur un endpoint V1 specifique."""
        if self._is_circuit_open():
            return None

        url = f'{self.base_url}{path}'
        try:
            resp = self._session.get(
                url, params=params or {},
                timeout=timeout or self.timeout
            )
            if resp.status_code == 404:
                return None
            if resp.status_code == 429:
                logger.warning('[OPEN-WX] Rate limit sur %s', path)
                self._record_failure()
                return None
            resp.raise_for_status()
            self._consecutive_failures = 0
            return resp.json()

        except requests.exceptions.ConnectionError:
            logger.warning('[OPEN-WX] Connexion refusee (service down?)')
            self._record_failure()
            return None
        except requests.exceptions.Timeout:
            logger.debug('[OPEN-WX] Timeout %s', path)
            return None  # Timeout individuel = pas un echec circuit breaker
        except requests.exceptions.RequestException as e:
            logger.warning('[OPEN-WX] Erreur %s: %s', path, e)
            self._record_failure()
            return None
        except (ValueError, KeyError):
            return None

    # ------------------------------------------------------------------
    # Circuit breaker
    # ------------------------------------------------------------------

    def _is_circuit_open(self) -> bool:
        if self._consecutive_failures >= self._MAX_FAILURES:
            if time.time() < self._circuit_open_until:
                return True
            self._consecutive_failures = 0
        return False

    def _record_failure(self):
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._MAX_FAILURES:
            self._circuit_open_until = time.time() + self._COOLDOWN_S
            logger.warning('[OPEN-WX] Circuit breaker OUVERT pour %ds',
                           self._COOLDOWN_S)
