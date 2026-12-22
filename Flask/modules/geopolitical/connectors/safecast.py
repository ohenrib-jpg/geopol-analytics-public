"""
Safecast Connector — EMMA Intelligence Platform
Mesures radiologiques citoyennes mondiales (réseau de capteurs Geiger).

Source : https://api.safecast.org/measurements.json (public, pas d'auth)

Strategy :
- Requête paginée (limit=500) avec bbox optionnel
- Seuil anomalie : > 0.5 μSv/h (équivalent ~5× fond naturel moyen)
- Fond naturel moyen mondial : ~0.10–0.12 μSv/h
- TTL cache : 3h (capteurs temps-réel mais pas critical)
- Fallback statique : 12 stations de référence connues (Fukushima, Chernobyl, etc.)

GeoJSON output : feature par mesure, couleur vert/orange/rouge selon niveau.
"""

import logging
import urllib.request
import urllib.error
import urllib.parse
import json
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
_API_BASE   = 'https://api.safecast.org'
_MEASURE_EP = '/measurements.json'
_CACHE_TTL  = 10800  # 3h
_TIMEOUT    = 15
_PAGE_LIMIT = 500    # max items par requête

# Seuils μSv/h
_THRESHOLD_ELEVATED  = 0.23   # 2× fond naturel moyen
_THRESHOLD_HIGH      = 0.5    # ~4× fond → zone d'attention
_THRESHOLD_CRITICAL  = 1.0    # zone potentiellement dangereuse


class SafecastConnector:
    """
    Connecteur Safecast — mesures radiologiques citoyennes.

    Pas de clé API. Utilisation raisonnée (pas de polling intensif).
    """

    # Plus de données statiques — retourne [] si API indisponible

    def __init__(self):
        self._cache: Optional[Dict] = None
        self._cache_ts: Optional[datetime] = None
        self._anomaly_cache: Optional[Dict] = None
        self._anomaly_cache_ts: Optional[datetime] = None

    # ── Méthodes publiques ────────────────────────────────────────────────────

    def get_measurements_geojson(
        self,
        bbox: Optional[str] = None,
        limit: int = 200,
        anomalies_only: bool = False,
    ) -> Dict[str, Any]:
        """
        GeoJSON des mesures radiologiques.

        Args:
            bbox:           'min_lat,min_lng,max_lat,max_lng' (optionnel)
            limit:          max features retournées
            anomalies_only: si True, retourne seulement les mesures > seuil élevé
        """
        cache_key = f'{bbox}_{limit}_{anomalies_only}'
        if self._cache and self._cache_ts and self._cache.get('_key') == cache_key and \
                (datetime.utcnow() - self._cache_ts).total_seconds() < _CACHE_TTL:
            return self._cache

        measurements = self._fetch(bbox=bbox, limit=min(limit, _PAGE_LIMIT))
        if not measurements:
            measurements = []
            logger.warning('[SAFECAST] API indisponible, retour liste vide')
        else:
            logger.info('[SAFECAST] %d mesures récupérées', len(measurements))

        if anomalies_only:
            measurements = [m for m in measurements if m.get('value', 0) >= _THRESHOLD_ELEVATED]

        geojson = self._to_geojson(measurements[:limit])
        geojson['_key'] = cache_key
        self._cache = geojson
        self._cache_ts = datetime.utcnow()
        return geojson

    def get_anomalies_geojson(self, limit: int = 100) -> Dict[str, Any]:
        """Shortcut : seulement les mesures au-dessus du seuil élevé."""
        return self.get_measurements_geojson(anomalies_only=True, limit=limit)

    # ── Fetch API ─────────────────────────────────────────────────────────────

    def _fetch(self, bbox: Optional[str] = None, limit: int = 200) -> Optional[List[Dict]]:
        try:
            params: Dict[str, Any] = {
                'limit': limit,
                'order': 'captured_at desc',
            }
            if bbox:
                # Safecast format: distance=X&latitude=Y&longitude=Z (circle)
                # ou on filtre les features en post-traitement après récupération globale
                pass  # bbox géré côté client via filtrage post-fetch

            qs = urllib.parse.urlencode(params)
            url = f'{_API_BASE}{_MEASURE_EP}?{qs}'
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'EMMA-GEOPOL/1.0', 'Accept': 'application/json'}
            )
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                data = json.loads(resp.read().decode())

            if not isinstance(data, list):
                return None

            measurements = []
            for item in data:
                lat = item.get('latitude')
                lng = item.get('longitude')
                if lat is None or lng is None:
                    continue
                # Valeur en cpm → μSv/h via facteur Safecast (0.0057 par défaut pour LND-712)
                value_cpm  = item.get('value')
                value_usvh = None
                if value_cpm is not None:
                    unit = (item.get('unit') or '').lower()
                    if 'cpm' in unit:
                        value_usvh = round(value_cpm * 0.0057, 4)
                    elif 'usv' in unit or 'μsv' in unit:
                        value_usvh = round(value_cpm, 4)
                    else:
                        value_usvh = round(value_cpm * 0.0057, 4)

                measurements.append({
                    'id':          item.get('id'),
                    'lat':         float(lat),
                    'lng':         float(lng),
                    'value':       value_usvh,
                    'value_raw':   value_cpm,
                    'unit':        'μSv/h',
                    'device':      item.get('device_id'),
                    'captured_at': item.get('captured_at', ''),
                    'static':      False,
                })

            # Filtrage bbox si fourni
            if bbox and measurements:
                try:
                    min_lat, min_lng, max_lat, max_lng = map(float, bbox.split(','))
                    measurements = [
                        m for m in measurements
                        if min_lat <= m['lat'] <= max_lat and min_lng <= m['lng'] <= max_lng
                    ]
                except Exception:
                    pass

            return measurements if measurements else None

        except Exception as exc:
            logger.debug('[SAFECAST] API indisponible: %s', exc)
            return None

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _static_measurements(self) -> List[Dict]:
        """Retourne liste vide — plus de données statiques."""
        return []

    @staticmethod
    def _classify(value_usvh: Optional[float]) -> tuple:
        """Retourne (level, color) selon le niveau de radiation."""
        if value_usvh is None:
            return ('unknown', '#888888')
        if value_usvh >= _THRESHOLD_CRITICAL:
            return ('critical', '#FF2222')
        if value_usvh >= _THRESHOLD_HIGH:
            return ('high',     '#FF8C00')
        if value_usvh >= _THRESHOLD_ELEVATED:
            return ('elevated', '#FFD700')
        return ('normal',   '#44BB44')

    @staticmethod
    def _to_geojson(measurements: List[Dict]) -> Dict:
        features = []
        for m in measurements:
            level, color = SafecastConnector._classify(m.get('value'))
            features.append({
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [m['lng'], m['lat']],
                },
                'properties': {
                    'id':          m.get('id'),
                    'value_usvh':  m.get('value'),
                    'value_raw':   m.get('value_raw'),
                    'unit':        m.get('unit', 'μSv/h'),
                    'level':       level,
                    'color':       color,
                    'device':      m.get('device'),
                    'captured_at': m.get('captured_at', ''),
                    'name':        m.get('name', ''),
                    'static':      m.get('static', False),
                    'source':      'Safecast',
                },
            })
        return {
            'type': 'FeatureCollection',
            'features': features,
            'meta': {
                'count':                len(features),
                'fetched_at':           datetime.utcnow().isoformat() + 'Z',
                'source':               'Safecast',
                'threshold_elevated':   _THRESHOLD_ELEVATED,
                'threshold_high':       _THRESHOLD_HIGH,
                'threshold_critical':   _THRESHOLD_CRITICAL,
            },
        }

    def health_check(self) -> Dict[str, Any]:
        try:
            url = f'{_API_BASE}{_MEASURE_EP}?limit=1'
            req = urllib.request.Request(url, headers={'User-Agent': 'EMMA-GEOPOL/1.0'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                return {'status': 'ok', 'http': resp.status}
        except Exception as exc:
            return {'status': 'offline', 'error': str(exc)}


# Singleton global
safecast_connector = SafecastConnector()
