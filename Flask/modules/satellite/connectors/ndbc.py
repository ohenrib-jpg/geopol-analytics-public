"""Bouées NDBC (NOAA) lues directement : fichier des dernières observations de toutes les stations (lot 8 de l'audit
fonctionnel, 20/12/2026).

Défaut corrigé : le résumé océanique passait par le service local Open-WX (`:5580`), qui listait 1 945 bouées mais dont
aucune fiche n'était lisible (A18 : « 0 fiche lue », à chaque passage). Le NDBC publie librement
`latest_obs.txt` : une ligne par station, la dernière observation, datée (UTC), « MM » pour une valeur manquante.
Essai du 20/12/2026 : réponse 200, 802 lignes, observations de 17:00 UTC.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import requests

LATEST_OBS_URL = 'https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt'
MAX_AGE_HOURS = 6          # une observation plus ancienne n'entre pas dans le résumé
HIGH_WAVES_M = 4.0
HIGH_WIND_MS = 25.0
PARAMS = {'WTMP': ('water_temp', '°C'), 'WVHT': ('wave_height', 'm'), 'WSPD': ('wind_speed', 'm/s'),
          'ATMP': ('air_temp', '°C'), 'PRES': ('pressure', 'hPa')}


def _num(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None                     # « MM » : manquant


def parse_latest_obs(text: str) -> List[Dict]:
    """Stations du fichier : id, lat, lon, date d'observation (UTC), valeurs (None si « MM »)."""
    lines = text.splitlines()
    header = next((l.lstrip('#').split() for l in lines if l.startswith('#STN')), None)
    if not header:
        return []
    out = []
    for line in lines:
        if not line.strip() or line.startswith('#'):
            continue
        parts = line.split()
        if len(parts) < len(header):
            continue
        row = dict(zip(header, parts))
        try:
            at = datetime(int(row['YYYY']), int(row['MM']), int(row['DD']), int(row['hh']), int(row['mm']),
                          tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        out.append({'id': row['STN'], 'lat': _num(row.get('LAT')), 'lon': _num(row.get('LON')), 'observed_at': at,
                    'values': {k: _num(row.get(k)) for k in PARAMS}})
    return out


def summarize(stations: List[Dict], now: Optional[datetime] = None) -> Dict:
    """Résumé au format attendu par la page Environnement ; {'error'} si aucune observation récente."""
    now = now or datetime.now(timezone.utc)
    recent = [s for s in stations if now - s['observed_at'] <= timedelta(hours=MAX_AGE_HOURS)]
    if not recent:
        return {'error': f'NDBC : {len(stations)} stations, aucune observation de moins de {MAX_AGE_HOURS} h',
                'buoys_count': len(stations)}
    readings, extremes = [], []
    vals = {k: [] for k in PARAMS}
    for s in recent:
        for code, (param, unit) in PARAMS.items():
            v = s['values'].get(code)
            if v is None:
                continue
            vals[code].append(v)
            entry = {'buoy_id': s['id'], 'name': '', 'lat': s['lat'], 'lon': s['lon'], 'parameter': param,
                     'value': v, 'unit': unit, 'observed_at': s['observed_at'].isoformat()}
            readings.append(entry)
            if code == 'WVHT' and v > HIGH_WAVES_M:
                extremes.append({**entry, 'alert': 'high_waves'})
            elif code == 'WSPD' and v > HIGH_WIND_MS:
                extremes.append({**entry, 'alert': 'high_wind'})
    if not readings:
        return {'error': f'NDBC : {len(recent)} stations récentes, aucune mesure chiffrée', 'buoys_count': len(stations)}
    stats = {}
    if vals['WTMP']:
        stats['avg_sst_c'] = round(sum(vals['WTMP']) / len(vals['WTMP']), 1)
        stats['sst_count'] = len(vals['WTMP'])
    if vals['WVHT']:
        stats['max_wave_height_m'] = round(max(vals['WVHT']), 1)
        stats['avg_wave_height_m'] = round(sum(vals['WVHT']) / len(vals['WVHT']), 1)
    if vals['WSPD']:
        stats['max_wind_ms'] = round(max(vals['WSPD']), 1)
    newest = max(s['observed_at'] for s in recent)
    return {
        'buoys_count': len(stations), 'sampled': len(recent), 'readings_count': len(readings),
        'readings': readings[:150], 'stats': stats,
        'extremes': sorted(extremes, key=lambda e: e['value'], reverse=True)[:20],
        'observed_until': newest.isoformat(), 'max_age_hours': MAX_AGE_HOURS,
        'source': 'NOAA NDBC (latest_obs.txt)', 'timestamp': now.isoformat(),
    }


def fetch_ocean_summary(session=None, timeout: int = 30) -> Dict:
    http = session or requests
    try:
        resp = http.get(LATEST_OBS_URL, timeout=timeout, headers={'User-Agent': 'GEOPOL-Analytics/1.0'})
        if resp.status_code != 200:
            return {'error': f'NDBC HTTP {resp.status_code}'}
        return summarize(parse_latest_obs(resp.text))
    except Exception as e:
        return {'error': f'NDBC : {type(e).__name__}: {e}'}
